"""Employee and leave balance ORM models."""

import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class LeaveType(enum.StrEnum):
    """Allowed leave categories aligned with HR policy."""

    annual = "annual"
    sick = "sick"


class Employee(Base):
    """Synthetic employee profile stored in PostgreSQL."""

    __tablename__ = "employees"

    employee_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    department: Mapped[str] = mapped_column(String(100), nullable=False)
    employment_type: Mapped[str] = mapped_column(String(50), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    leave_balances: Mapped[list["LeaveBalance"]] = relationship(
        back_populates="employee",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class LeaveBalance(Base):
    """Annual or sick leave balance per employee and calendar year.

    remaining_days is intentionally not stored and is calculated dynamically
    as entitled_days - used_days.
    """

    __tablename__ = "leave_balances"
    __table_args__ = (
        UniqueConstraint(
            "employee_id",
            "year",
            "leave_type",
            name="uq_leave_balances_employee_year_type",
        ),
        CheckConstraint("entitled_days >= 0", name="ck_leave_balances_entitled_non_negative"),
        CheckConstraint("used_days >= 0", name="ck_leave_balances_used_non_negative"),
        CheckConstraint(
            "used_days <= entitled_days",
            name="ck_leave_balances_used_lte_entitled",
        ),
        CheckConstraint("year >= 2000 AND year <= 2100", name="ck_leave_balances_valid_year"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    employee_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("employees.employee_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    leave_type: Mapped[LeaveType] = mapped_column(
        Enum(
            LeaveType,
            name="leave_type",
            native_enum=True,
            create_constraint=True,
        ),
        nullable=False,
    )
    entitled_days: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    used_days: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    employee: Mapped[Employee] = relationship(back_populates="leave_balances")

    @property
    def remaining_days(self) -> Decimal:
        """Compute remaining leave days dynamically."""
        return self.entitled_days - self.used_days
