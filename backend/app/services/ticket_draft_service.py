"""Service layer for server-persisted ticket drafts, HITL approval, and idempotent creation."""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.ticket import Ticket, TicketDraft, TicketDraftStatus, TicketStatus
from app.security.output_guardrail import OutputGuardrail

logger = logging.getLogger(__name__)

ALLOWED_TICKET_CATEGORIES = frozenset(
    {"IT Support", "HR Support", "Access & Security", "Equipment"}
)
ALLOWED_TICKET_PRIORITIES = frozenset({"low", "medium", "high", "urgent"})
DEFAULT_DRAFT_TTL_MINUTES = 15


class DraftValidationError(ValueError):
    """Raised when ticket draft fields or session identifiers are invalid."""


class DraftNotFoundError(ValueError):
    """Raised when a ticket draft ID does not exist."""


class DraftSessionMismatchError(PermissionError):
    """Raised when confirmation or cancellation is attempted from a different session."""


class DraftExpiredError(ValueError):
    """Raised when a ticket draft has passed its expiration timestamp."""


class DraftStateError(ValueError):
    """Raised when a draft is in an incompatible state (e.g., cancelled or unapproved)."""


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _normalize_session_id(session_id: str) -> str:
    if not isinstance(session_id, str):
        raise DraftValidationError("session_id must be a string.")
    cleaned = session_id.strip()
    if not cleaned or len(cleaned) > 64:
        raise DraftValidationError("session_id must be between 1 and 64 characters.")
    return cleaned


def _normalize_category(category: str | None) -> str:
    if not category or not isinstance(category, str):
        return "IT Support"
    cleaned = category.strip()
    for allowed in ALLOWED_TICKET_CATEGORIES:
        if allowed.lower() == cleaned.lower():
            return allowed
    return "IT Support"


def _normalize_priority(priority: str | None) -> str:
    if not priority or not isinstance(priority, str):
        return "medium"
    cleaned = priority.strip().lower()
    return cleaned if cleaned in ALLOWED_TICKET_PRIORITIES else "medium"


def create_ticket_draft(
    db: Session,
    session_id: str,
    title: str,
    description: str,
    category: str | None = "IT Support",
    priority: str | None = "medium",
    ttl_minutes: int = DEFAULT_DRAFT_TTL_MINUTES,
) -> TicketDraft:
    """Sanitize and persist a pending ticket draft bound to the originating demo session."""
    clean_session = _normalize_session_id(session_id)
    guardrail = OutputGuardrail()
    clean_title = guardrail.redact_text((title or "").strip()).text[:200].strip()
    clean_desc = guardrail.redact_text((description or "").strip()).text[:5000].strip()

    if len(clean_title) < 3:
        raise DraftValidationError("Ticket title must contain at least 3 characters.")
    if len(clean_desc) < 10:
        raise DraftValidationError("Ticket description must contain at least 10 characters.")

    draft = TicketDraft(
        session_id=clean_session,
        title=clean_title,
        description=clean_desc,
        category=_normalize_category(category),
        priority=_normalize_priority(priority),
        status=TicketDraftStatus.pending,
        expires_at=_utcnow() + timedelta(minutes=max(1, ttl_minutes)),
    )
    db.add(draft)
    db.commit()
    db.refresh(draft)
    logger.info("Created pending ticket draft id=%s category=%s", draft.id, draft.category)
    return draft


def approve_draft_for_execution(
    db: Session,
    draft_id: uuid.UUID,
    session_id: str,
) -> tuple[TicketDraft, Ticket | None]:
    """Verify session binding, expiration, and state; mark draft approved or return existing ticket.

    Returns (draft, existing_ticket_if_already_confirmed).
    """
    clean_session = _normalize_session_id(session_id)
    stmt = select(TicketDraft).where(TicketDraft.id == draft_id).with_for_update()
    draft = db.scalar(stmt)
    if draft is None:
        raise DraftNotFoundError("Ticket draft was not found.")

    if draft.session_id != clean_session:
        raise DraftSessionMismatchError("Ticket draft does not belong to this session.")

    if draft.status == TicketDraftStatus.cancelled:
        raise DraftStateError("This ticket draft has already been cancelled.")

    if draft.status == TicketDraftStatus.confirmed and draft.confirmed_ticket_id is not None:
        existing = db.scalar(select(Ticket).where(Ticket.id == draft.confirmed_ticket_id))
        if existing is not None:
            return draft, existing

    now = _utcnow()
    if draft.expires_at <= now or draft.status == TicketDraftStatus.expired:
        draft.status = TicketDraftStatus.expired
        db.commit()
        raise DraftExpiredError("This ticket draft has expired. Please create a new request.")

    draft.status = TicketDraftStatus.approved
    draft.approved_at = now
    db.commit()
    db.refresh(draft)
    return draft, None


def execute_approved_draft(
    db: Session,
    draft_id: uuid.UUID,
    session_id: str,
) -> dict[str, Any]:
    """Create a Ticket strictly from a server-approved TicketDraft, idempotently."""
    clean_session = _normalize_session_id(session_id)
    stmt = select(TicketDraft).where(TicketDraft.id == draft_id).with_for_update()
    draft = db.scalar(stmt)
    if draft is None:
        raise DraftNotFoundError("Ticket draft was not found.")

    if draft.session_id != clean_session:
        raise DraftSessionMismatchError("Ticket draft does not belong to this session.")

    if draft.status == TicketDraftStatus.confirmed and draft.confirmed_ticket_id is not None:
        existing = db.scalar(select(Ticket).where(Ticket.id == draft.confirmed_ticket_id))
        if existing is not None:
            return _ticket_payload(existing, draft.id, idempotent_replay=True)

    if draft.status != TicketDraftStatus.approved:
        raise DraftStateError(
            "Ticket draft is not server-approved. Human confirmation is required."
        )

    if draft.expires_at <= _utcnow():
        draft.status = TicketDraftStatus.expired
        db.commit()
        raise DraftExpiredError("This ticket draft has expired.")

    ticket = Ticket(
        title=draft.title,
        description=draft.description,
        status=TicketStatus.open,
        category=draft.category,
        priority=draft.priority,
        source_draft_id=draft.id,
    )
    try:
        db.add(ticket)
        db.flush()
        draft.status = TicketDraftStatus.confirmed
        draft.confirmed_ticket_id = ticket.id
        db.commit()
        db.refresh(ticket)
        logger.info("Created ticket id=%s from approved draft=%s", ticket.id, draft.id)
        return _ticket_payload(ticket, draft.id, idempotent_replay=False)
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(Ticket).where(Ticket.source_draft_id == draft.id))
        if existing is None:
            raise
        return _ticket_payload(existing, draft.id, idempotent_replay=True)


def cancel_ticket_draft(
    db: Session,
    draft_id: uuid.UUID,
    session_id: str,
) -> TicketDraft:
    """Cancel a pending ticket draft bound to the originating session."""
    clean_session = _normalize_session_id(session_id)
    stmt = select(TicketDraft).where(TicketDraft.id == draft_id).with_for_update()
    draft = db.scalar(stmt)
    if draft is None:
        raise DraftNotFoundError("Ticket draft was not found.")

    if draft.session_id != clean_session:
        raise DraftSessionMismatchError("Ticket draft does not belong to this session.")

    if draft.status == TicketDraftStatus.confirmed:
        raise DraftStateError("Cannot cancel a ticket draft that has already been confirmed.")

    if draft.status != TicketDraftStatus.cancelled:
        draft.status = TicketDraftStatus.cancelled
        db.commit()
        db.refresh(draft)
    return draft


def _ticket_payload(
    ticket: Ticket, draft_id: uuid.UUID, idempotent_replay: bool
) -> dict[str, Any]:
    return {
        "ticket_id": str(ticket.id),
        "draft_id": str(draft_id),
        "title": ticket.title,
        "description": ticket.description,
        "status": ticket.status.value,
        "category": ticket.category,
        "priority": ticket.priority,
        "created_at": ticket.created_at.isoformat(),
        "idempotent_replay": idempotent_replay,
    }
