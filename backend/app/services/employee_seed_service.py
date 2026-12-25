"""Idempotent synthetic employee and leave balance seeding."""

import logging
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.employee import Employee, LeaveBalance, LeaveType

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SeedLeaveSpec:
    """Synthetic leave balance specification for one year and leave type."""

    year: int
    leave_type: LeaveType
    entitled_days: Decimal
    used_days: Decimal


@dataclass(frozen=True)
class SeedEmployeeSpec:
    """Synthetic employee profile and leave balance specifications."""

    employee_id: str
    name: str
    department: str
    employment_type: str
    balances: tuple[SeedLeaveSpec, ...]


@dataclass(frozen=True)
class SeedSummary:
    """Counts from an idempotent seed run."""

    employees_inserted: int
    employees_unchanged: int
    employees_updated: int
    balances_inserted: int
    balances_unchanged: int
    balances_updated: int


SYNTHETIC_EMPLOYEES: tuple[SeedEmployeeSpec, ...] = (
    SeedEmployeeSpec(
        employee_id="E101",
        name="Aarav Mehta",
        department="Engineering",
        employment_type="full_time",
        balances=(
            SeedLeaveSpec(2026, LeaveType.annual, Decimal("18.00"), Decimal("4.50")),
            SeedLeaveSpec(2026, LeaveType.sick, Decimal("10.00"), Decimal("1.00")),
        ),
    ),
    SeedEmployeeSpec(
        employee_id="E102",
        name="Priya Nair",
        department="Product",
        employment_type="full_time",
        balances=(
            SeedLeaveSpec(2026, LeaveType.annual, Decimal("18.00"), Decimal("7.00")),
            SeedLeaveSpec(2026, LeaveType.sick, Decimal("10.00"), Decimal("2.00")),
        ),
    ),
    SeedEmployeeSpec(
        employee_id="E103",
        name="Rohan Kapoor",
        department="IT Operations",
        employment_type="full_time",
        balances=(
            SeedLeaveSpec(2026, LeaveType.annual, Decimal("18.00"), Decimal("12.00")),
            SeedLeaveSpec(2026, LeaveType.sick, Decimal("10.00"), Decimal("0.00")),
        ),
    ),
    SeedEmployeeSpec(
        employee_id="E104",
        name="Meera Iyer",
        department="People Operations",
        employment_type="part_time",
        balances=(
            SeedLeaveSpec(2026, LeaveType.annual, Decimal("9.00"), Decimal("1.50")),
            SeedLeaveSpec(2026, LeaveType.sick, Decimal("10.00"), Decimal("3.00")),
        ),
    ),
    SeedEmployeeSpec(
        employee_id="E105",
        name="Kabir Sharma",
        department="Customer Support",
        employment_type="full_time",
        balances=(
            SeedLeaveSpec(2026, LeaveType.annual, Decimal("18.00"), Decimal("18.00")),
            SeedLeaveSpec(2026, LeaveType.sick, Decimal("10.00"), Decimal("5.50")),
        ),
    ),
)


def seed_employees(db: Session) -> SeedSummary:
    """Idempotently seed synthetic employees and 2026 annual/sick leave balances."""
    emp_inserted = 0
    emp_unchanged = 0
    emp_updated = 0
    bal_inserted = 0
    bal_unchanged = 0
    bal_updated = 0

    for spec in SYNTHETIC_EMPLOYEES:
        employee = db.scalar(select(Employee).where(Employee.employee_id == spec.employee_id))
        if employee is None:
            employee = Employee(
                employee_id=spec.employee_id,
                name=spec.name,
                department=spec.department,
                employment_type=spec.employment_type,
            )
            db.add(employee)
            db.flush()
            emp_inserted += 1
        elif (
            employee.name != spec.name
            or employee.department != spec.department
            or employee.employment_type != spec.employment_type
        ):
            employee.name = spec.name
            employee.department = spec.department
            employee.employment_type = spec.employment_type
            emp_updated += 1
        else:
            emp_unchanged += 1

        for bal_spec in spec.balances:
            existing_bal = db.scalar(
                select(LeaveBalance).where(
                    LeaveBalance.employee_id == spec.employee_id,
                    LeaveBalance.year == bal_spec.year,
                    LeaveBalance.leave_type == bal_spec.leave_type,
                )
            )
            if existing_bal is None:
                db.add(
                    LeaveBalance(
                        employee_id=spec.employee_id,
                        year=bal_spec.year,
                        leave_type=bal_spec.leave_type,
                        entitled_days=bal_spec.entitled_days,
                        used_days=bal_spec.used_days,
                    )
                )
                bal_inserted += 1
            elif (
                existing_bal.entitled_days != bal_spec.entitled_days
                or existing_bal.used_days != bal_spec.used_days
            ):
                existing_bal.entitled_days = bal_spec.entitled_days
                existing_bal.used_days = bal_spec.used_days
                bal_updated += 1
            else:
                bal_unchanged += 1

    db.commit()
    summary = SeedSummary(
        employees_inserted=emp_inserted,
        employees_unchanged=emp_unchanged,
        employees_updated=emp_updated,
        balances_inserted=bal_inserted,
        balances_unchanged=bal_unchanged,
        balances_updated=bal_updated,
    )
    logger.info("Employee seed complete: %s", summary)
    return summary
