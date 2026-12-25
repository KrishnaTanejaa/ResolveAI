"""Assistant API v1 endpoints for HR/IT policy RAG."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.assistant import AskRequest, AskResponse, Citation
from app.services.embedding_service import EmbeddingProvider, get_embedding_provider
from app.services.llm_service import (
    LLMConfigurationError,
    LLMProvider,
    LLMProviderError,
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


@router.post(
    "/ask",
    response_model=AskResponse,
    status_code=status.HTTP_200_OK,
)
def ask_assistant(
    payload: AskRequest,
    db: Annotated[Session, Depends(get_db)],
    rag_service: Annotated[RAGService, Depends(get_rag_service)],
) -> AskResponse:
    """Answer an HR/IT policy question with grounded citations."""
    try:
        result = rag_service.answer_question(db=db, question=payload.question)
    except LLMConfigurationError as exc:
        logger.warning("Assistant request rejected due to missing LLM configuration")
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
        logger.error("Database error during assistant retrieval: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to query policy knowledge base due to an internal error.",
        ) from exc

    return AskResponse(
        answer=result.answer,
        status=result.status,
        citations=[
            Citation(
                document=c.document,
                section=c.section,
                source=c.source,
                chunk_id=c.chunk_id,
            )
            for c in result.citations
        ],
    )
