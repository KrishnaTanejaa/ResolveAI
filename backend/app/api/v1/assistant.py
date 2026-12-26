"""Assistant API v1 endpoint orchestrated by LangGraph."""

import logging
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent.graph import ResolveAIAgent
from app.db.session import get_db
from app.mcp.client import EmployeeMCPClient
from app.schemas.assistant import AskRequest, AskResponse, Citation
from app.services.embedding_service import EmbeddingProvider, get_embedding_provider
from app.services.llm_service import (
    LLMConfigurationError,
    LLMProvider,
    LLMProviderError,
    LLMServiceUnavailableError,
    get_llm_provider,
)
from app.services.rag_service import RAGService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/assistant", tags=["assistant"])


def get_rag_service(
    embedding_provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    llm_provider: Annotated[LLMProvider, Depends(get_llm_provider)],
) -> RAGService:
    """Construct a RAGService with injectable embedding and LLM providers."""
    return RAGService(
        embedding_provider=embedding_provider,
        llm_provider=llm_provider,
    )


def get_mcp_client_factory() -> Callable[[], EmployeeMCPClient]:
    """Return a factory creating EmployeeMCPClient instances."""
    return EmployeeMCPClient


def get_agent_service(
    db: Annotated[Session, Depends(get_db)],
    rag_service: Annotated[RAGService, Depends(get_rag_service)],
    llm_provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    mcp_client_factory: Annotated[
        Callable[[], EmployeeMCPClient], Depends(get_mcp_client_factory)
    ],
) -> ResolveAIAgent:
    """Construct the compiled LangGraph agent with injectable dependencies."""
    return ResolveAIAgent(
        db=db,
        rag_service=rag_service,
        llm_provider=llm_provider,
        mcp_client_factory=mcp_client_factory,
    )


@router.post(
    "/ask",
    response_model=AskResponse,
    status_code=status.HTTP_200_OK,
)
async def ask_assistant(
    payload: AskRequest,
    agent: Annotated[ResolveAIAgent, Depends(get_agent_service)],
) -> AskResponse:
    """Answer HR/IT policy and employee queries via compiled LangGraph orchestration."""
    try:
        state = await agent.ainvoke(payload.question)
    except LLMConfigurationError as exc:
        logger.warning("Assistant request rejected due to missing LLM configuration")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except LLMServiceUnavailableError as exc:
        logger.warning("Assistant request failed due to temporary upstream LLM unavailability")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except LLMProviderError as exc:
        logger.warning("Assistant request failed due to upstream LLM provider error")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.error("Database error during assistant execution: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to query policy knowledge base due to an internal error.",
        ) from exc

    return AskResponse(
        answer=state["answer"],
        status=state["status"],
        citations=[
            Citation(
                document=c.document,
                section=c.section,
                source=c.source,
                chunk_id=c.chunk_id,
            )
            for c in state.get("citations", [])
        ],
        route_used=state.get("route_used", "rag"),
        tools_used=state.get("tools_used", []),
        redactions_applied=state.get("redactions_applied", []),
        timings_ms=state.get("timings_ms", {}),
        llm_calls=state.get("llm_calls", 0),
        llm_retries=state.get("llm_retries", 0),
    )
