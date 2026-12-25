"""Service layer for ticket persistence and retrieval."""

import logging
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.ticket import Ticket, TicketStatus
from app.schemas.ticket import TicketCreate

logger = logging.getLogger(__name__)


def create_ticket(db: Session, payload: TicketCreate) -> Ticket:
    """Persist a new ticket with default 'open' status."""
    ticket = Ticket(
        title=payload.title,
        description=payload.description,
        status=TicketStatus.open,
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    logger.info("Created ticket id=%s status=%s", ticket.id, ticket.status.value)
    return ticket


def get_ticket_by_id(db: Session, ticket_id: uuid.UUID) -> Ticket | None:
    """Fetch a single ticket by UUID, or return None if not found."""
    stmt = select(Ticket).where(Ticket.id == ticket_id)
    return db.scalar(stmt)


def list_tickets(db: Session, limit: int, offset: int) -> tuple[list[Ticket], int]:
    """Return a deterministically ordered page of tickets and the total count."""
    total_stmt = select(func.count()).select_from(Ticket)
    total = db.scalar(total_stmt) or 0

    items_stmt = (
        select(Ticket)
        .order_by(Ticket.created_at.desc(), Ticket.id.desc())
        .limit(limit)
        .offset(offset)
    )
    items = list(db.scalars(items_stmt).all())
    return items, total
