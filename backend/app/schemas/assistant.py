"""Pydantic schemas for the HR/IT policy RAG assistant endpoint."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class AskRequest(BaseModel):
    """Request payload for asking the HR/IT policy assistant."""

    question: str = Field(..., min_length=3, max_length=1000)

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


class AskResponse(BaseModel):
    """Structured response from the ResolveAI LangGraph assistant."""

    answer: str
    status: Literal[
        "answered",
        "insufficient_context",
        "clarification_needed",
        "out_of_scope",
        "blocked",
    ]
    citations: list[Citation] = Field(default_factory=list)
    route_used: Literal["rag", "mcp", "both", "clarification", "refusal", "blocked"] = "rag"
    tools_used: list[str] = Field(default_factory=list)
    redactions_applied: list[str] = Field(default_factory=list)
    timings_ms: dict[str, float] = Field(default_factory=dict)
    llm_calls: int = 0
    llm_retries: int = 0
