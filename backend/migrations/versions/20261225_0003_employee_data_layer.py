"""Add employees and leave_balances tables for Milestone 4.

Revision ID: 20261225_0003
Revises: 20261220_0002
Create Date: 2026-12-25 16:35:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "20261225_0003"
down_revision: str | Sequence[str] | None = "20261220_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create employees and leave_balances tables with constraints."""
    op.create_table(
        "employees",
        sa.Column("employee_id", sa.String(length=32), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("department", sa.String(length=100), nullable=False),
        sa.Column("employment_type", sa.String(length=50), nullable=False),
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

    leave_type_enum = postgresql.ENUM(
        "annual",
        "sick",
        name="leave_type",
        create_type=True,
    )

    op.create_table(
        "leave_balances",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "employee_id",
            sa.String(length=32),
            sa.ForeignKey("employees.employee_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("leave_type", leave_type_enum, nullable=False),
        sa.Column("entitled_days", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("used_days", sa.Numeric(precision=5, scale=2), nullable=False),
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
        sa.UniqueConstraint(
            "employee_id",
            "year",
            "leave_type",
            name="uq_leave_balances_employee_year_type",
        ),
        sa.CheckConstraint("entitled_days >= 0", name="ck_leave_balances_entitled_non_negative"),
        sa.CheckConstraint("used_days >= 0", name="ck_leave_balances_used_non_negative"),
        sa.CheckConstraint(
            "used_days <= entitled_days",
            name="ck_leave_balances_used_lte_entitled",
        ),
        sa.CheckConstraint("year >= 2000 AND year <= 2100", name="ck_leave_balances_valid_year"),
    )
    op.create_index("ix_leave_balances_employee_id", "leave_balances", ["employee_id"])


def downgrade() -> None:
    """Drop leave_balances and employees tables and leave_type enum."""
    op.drop_index("ix_leave_balances_employee_id", table_name="leave_balances")
    op.drop_table("leave_balances")
    op.drop_table("employees")
    postgresql.ENUM(name="leave_type").drop(op.get_bind(), checkfirst=True)
