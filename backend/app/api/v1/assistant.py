"""Assistant API v1 endpoints orchestrated by LangGraph and HITL ticket confirmation."""

import logging
import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent.graph import ResolveAIAgent
from app.db.session import get_db
from app.mcp.client import EmployeeMCPClient, MCPClientError, MCPToolError
from app.schemas.assistant import (
    AskRequest,
    AskResponse,
    Citation,
    TicketCancelResponse,
    TicketConfirmResponse,
    TicketDraftActionRequest,
    TicketDraftPreview,
)
from app.services.embedding_service import EmbeddingProvider, get_embedding_provider
from app.services.llm_service import (
    LLMConfigurationError,
    LLMProvider,
    LLMProviderError,
    LLMServiceUnavailableError,
    get_llm_provider,
)
from app.services.rag_service import RAGService
from app.services.ticket_draft_service import (
    DraftExpiredError,
    DraftNotFoundError,
    DraftSessionMismatchError,
    DraftStateError,
    DraftValidationError,
    approve_draft_for_execution,
    cancel_ticket_draft,
)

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
    """Answer HR/IT policy, employee, or ticket-draft queries via LangGraph orchestration."""
    try:
        state = await agent.ainvoke(payload.question, session_id=payload.session_id)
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

    raw_draft = state.get("ticket_draft")
    draft_preview = TicketDraftPreview(**raw_draft) if isinstance(raw_draft, dict) else None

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
        ticket_draft=draft_preview,
    )


@router.post(
    "/tickets/{draft_id}/confirm",
    response_model=TicketConfirmResponse,
    status_code=status.HTTP_200_OK,
)
async def confirm_ticket_draft(
    draft_id: uuid.UUID,
    payload: TicketDraftActionRequest,
    db: Annotated[Session, Depends(get_db)],
    mcp_client_factory: Annotated[
        Callable[[], EmployeeMCPClient], Depends(get_mcp_client_factory)
    ],
) -> TicketConfirmResponse:
    """Confirm a pending ticket draft and create the ticket idempotently via MCP."""
    try:
        draft, existing_ticket = approve_draft_for_execution(
            db=db,
            draft_id=draft_id,
            session_id=payload.session_id,
        )
    except DraftNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DraftSessionMismatchError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except DraftExpiredError as exc:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc)) from exc
    except (DraftStateError, DraftValidationError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    if existing_ticket is not None:
        return TicketConfirmResponse(
            ticket_id=existing_ticket.id,
            draft_id=draft.id,
            title=existing_ticket.title,
            description=existing_ticket.description,
            status=existing_ticket.status.value,
            category=existing_ticket.category,
            priority=existing_ticket.priority,
            idempotent_replay=True,
        )

    try:
        async with mcp_client_factory() as client:
            discovered = await client.list_tools()
            if "create_ticket" not in {t["name"] for t in discovered}:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Ticket creation MCP tool is unavailable.",
                )
            result = await client.create_ticket(
                draft_id=str(draft.id),
                session_id=payload.session_id,
            )
    except MCPToolError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except MCPClientError as exc:
        logger.warning("MCP client failure during ticket confirmation: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ticket service is temporarily unavailable via MCP.",
        ) from exc

    return TicketConfirmResponse(
        ticket_id=uuid.UUID(str(result["ticket_id"])),
        draft_id=uuid.UUID(str(result["draft_id"])),
        title=str(result["title"]),
        description=str(result["description"]),
        status=str(result["status"]),
        category=result.get("category"),
        priority=result.get("priority"),
        idempotent_replay=bool(result.get("idempotent_replay", False)),
    )


@router.post(
    "/tickets/{draft_id}/cancel",
    response_model=TicketCancelResponse,
    status_code=status.HTTP_200_OK,
)
def cancel_ticket_draft_endpoint(
    draft_id: uuid.UUID,
    payload: TicketDraftActionRequest,
    db: Annotated[Session, Depends(get_db)],
) -> TicketCancelResponse:
    """Cancel a pending ticket draft bound to the originating demo session."""
    try:
        draft = cancel_ticket_draft(
            db=db,
            draft_id=draft_id,
            session_id=payload.session_id,
        )
    except DraftNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DraftSessionMismatchError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (DraftStateError, DraftValidationError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return TicketCancelResponse(draft_id=draft.id, status="cancelled")
