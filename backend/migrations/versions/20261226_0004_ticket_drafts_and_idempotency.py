"""Add ticket_drafts table and unique tickets.source_draft_id for Milestone 11.

Revision ID: 20261226_0004
Revises: 20261225_0003
Create Date: 2026-12-26 18:20:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "20261226_0004"
down_revision: str | Sequence[str] | None = "20261225_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create ticket_drafts table and add unique source_draft_id FK on tickets."""
    draft_status_enum = postgresql.ENUM(
        "pending",
        "approved",
        "confirmed",
        "cancelled",
        "expired",
        name="ticket_draft_status",
        create_type=True,
    )

    op.create_table(
        "ticket_drafts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("priority", sa.String(length=50), nullable=False),
        sa.Column(
            "status",
            draft_status_enum,
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_ticket_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_ticket_drafts_session_id", "ticket_drafts", ["session_id"])

    op.add_column(
        "tickets",
        sa.Column(
            "source_draft_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("ticket_drafts.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_unique_constraint(
        "uq_tickets_source_draft_id",
        "tickets",
        ["source_draft_id"],
    )


def downgrade() -> None:
    """Remove source_draft_id from tickets and drop ticket_drafts table."""
    op.drop_constraint("uq_tickets_source_draft_id", "tickets", type_="unique")
    op.drop_column("tickets", "source_draft_id")
    op.drop_index("ix_ticket_drafts_session_id", table_name="ticket_drafts")
    op.drop_table("ticket_drafts")
    postgresql.ENUM(name="ticket_draft_status").drop(op.get_bind(), checkfirst=True)
