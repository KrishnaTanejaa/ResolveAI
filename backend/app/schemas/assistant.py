"""Pydantic schemas for the ResolveAI assistant and HITL ticket confirmation."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class AskRequest(BaseModel):
    """Request payload for asking the ResolveAI assistant."""

    question: str = Field(..., min_length=3, max_length=1000)
    session_id: str | None = Field(default=None, max_length=64)

    @field_validator("question")
    @classmethod
    def validate_non_blank_question(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 3:
            raise ValueError("Question must contain at least 3 non-whitespace characters.")
        return stripped


class Citation(BaseModel):
    """Server-validated source citation for a grounded answer."""

    document: str
    section: str
    source: str
    chunk_id: str


class TicketDraftPreview(BaseModel):
    """Preview metadata for a server-persisted pending ticket draft."""

    draft_id: str
    session_id: str
    title: str
    description: str
    category: str
    priority: str
    status: str
    expires_at: str


class AskResponse(BaseModel):
    """Structured response from the ResolveAI LangGraph assistant."""

    answer: str
    status: Literal[
        "answered",
        "insufficient_context",
        "clarification_needed",
        "out_of_scope",
        "blocked",
        "confirmation_required",
    ]
    citations: list[Citation] = Field(default_factory=list)
    route_used: Literal[
        "rag",
        "mcp",
        "both",
        "ticket_draft",
        "clarification",
        "refusal",
        "blocked",
    ] = "rag"
    tools_used: list[str] = Field(default_factory=list)
    redactions_applied: list[str] = Field(default_factory=list)
    timings_ms: dict[str, float] = Field(default_factory=dict)
    llm_calls: int = 0
    llm_retries: int = 0
    ticket_draft: TicketDraftPreview | None = None


class TicketDraftActionRequest(BaseModel):
    """Request body for confirming or cancelling a pending ticket draft."""

    session_id: str = Field(..., min_length=1, max_length=64)


class TicketConfirmResponse(BaseModel):
    """Response returned after idempotent MCP ticket creation."""

    ticket_id: uuid.UUID
    draft_id: uuid.UUID
    title: str
    description: str
    status: str
    category: str | None = None
    priority: str | None = None
    idempotent_replay: bool = False


class TicketCancelResponse(BaseModel):
    """Response returned after cancelling a pending ticket draft."""

    draft_id: uuid.UUID
    status: Literal["cancelled"]
