"""Enable pgvector extension and create tickets table.

Revision ID: 20261218_0001
Revises:
Create Date: 2026-12-18 18:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "20261218_0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Enable pgvector and create the tickets table."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    ticket_status_enum = postgresql.ENUM(
        "open",
        "in_progress",
        "awaiting_approval",
        "resolved",
        "rejected",
        name="ticket_status",
        create_type=True,
    )

    op.create_table(
        "tickets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "status",
            ticket_status_enum,
            nullable=False,
            server_default=sa.text("'open'"),
        ),
        sa.Column("category", sa.String(length=100), nullable=True),
        sa.Column("priority", sa.String(length=50), nullable=True),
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
    op.create_index("ix_tickets_created_at_id", "tickets", ["created_at", "id"])


def downgrade() -> None:
    """Drop tickets table and ticket_status enum."""
    op.drop_index("ix_tickets_created_at_id", table_name="tickets")
    op.drop_table("tickets")
    postgresql.ENUM(name="ticket_status").drop(op.get_bind(), checkfirst=True)
