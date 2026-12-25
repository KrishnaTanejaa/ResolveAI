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
    """Structured response from the HR/IT policy assistant."""

    answer: str
    status: Literal["answered", "insufficient_context"]
    citations: list[Citation] = Field(default_factory=list)
