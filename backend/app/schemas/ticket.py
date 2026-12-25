"""Pydantic schemas for Ticket and health endpoints."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.ticket import TicketStatus


class HealthResponse(BaseModel):
    """Liveness check response."""

    status: str
    service: str
    version: str


class ReadinessResponse(BaseModel):
    """Database readiness check response."""

    status: str
    database: str


class TicketCreate(BaseModel):
    """Request schema for creating a new support ticket."""

    title: str = Field(..., min_length=3, max_length=200, description="Short ticket summary")
    description: str = Field(
        ...,
        min_length=10,
        max_length=5000,
        description="Detailed description of the IT issue",
    )

    @field_validator("title", "description", mode="before")
    @classmethod
    def strip_and_reject_blank(cls, value: object) -> object:
        """Trim surrounding whitespace and reject blank or whitespace-only values."""
        if not isinstance(value, str):
            return value
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be blank or whitespace-only.")
        return stripped


class TicketResponse(BaseModel):
    """Response schema representing a persisted support ticket."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    description: str
    status: TicketStatus
    category: str | None
    priority: str | None
    created_at: datetime
    updated_at: datetime


class TicketListResponse(BaseModel):
    """Paginated response schema for listing tickets."""

    items: list[TicketResponse]
    total: int
    limit: int
    offset: int
