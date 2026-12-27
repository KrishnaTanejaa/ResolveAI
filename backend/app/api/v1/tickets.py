"""Ticket API v1 endpoints."""

import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.ticket import TicketCreate, TicketListResponse, TicketResponse
from app.services import ticket_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/tickets", tags=["tickets"])


@router.post(
    "",
    response_model=TicketResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_ticket(
    payload: TicketCreate,
    db: Annotated[Session, Depends(get_db)],
) -> TicketResponse:
    """Create and persist a new IT support ticket (disabled by default; requires HITL)."""
    if not get_settings().enable_direct_ticket_api:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Direct ticket creation is disabled. "
                "Use the ResolveAI assistant with human-in-the-loop confirmation."
            ),
        )
    try:
        ticket = ticket_service.create_ticket(db=db, payload=payload)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("Database error while creating ticket: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create ticket due to an internal error.",
        ) from exc
    return TicketResponse.model_validate(ticket)


@router.get(
    "",
    response_model=TicketListResponse,
    status_code=status.HTTP_200_OK,
)
def list_tickets(
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[
        int, Query(ge=1, le=100, description="Maximum tickets to return")
    ] = 20,
    offset: Annotated[
        int, Query(ge=0, description="Number of tickets to skip")
    ] = 0,
) -> TicketListResponse:
    """List persisted tickets with bounded pagination and deterministic ordering."""
    try:
        items, total = ticket_service.list_tickets(db=db, limit=limit, offset=offset)
    except SQLAlchemyError as exc:
        logger.error("Database error while listing tickets: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve tickets due to an internal error.",
        ) from exc

    return TicketListResponse(
        items=[TicketResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{ticket_id}",
    response_model=TicketResponse,
    status_code=status.HTTP_200_OK,
)
def get_ticket(
    ticket_id: uuid.UUID,
    db: Annotated[Session, Depends(get_db)],
) -> TicketResponse:
    """Retrieve a single ticket by its UUID."""
    try:
        ticket = ticket_service.get_ticket_by_id(db=db, ticket_id=ticket_id)
    except SQLAlchemyError as exc:
        logger.error(
            "Database error while fetching ticket id=%s: %s",
            ticket_id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve ticket due to an internal error.",
        ) from exc

    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found",
        )
    return TicketResponse.model_validate(ticket)
