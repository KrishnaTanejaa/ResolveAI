"""Integration and constraint tests for Milestone 4 Employee Data Layer."""

from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.employee import Employee, LeaveBalance, LeaveType
from app.services.employee_seed_service import seed_employees
from app.services.employee_service import (
    EmployeeNotFoundError,
    InvalidEmployeeQueryError,
    LeaveBalanceNotFoundError,
    calculate_remaining_days,
    get_employee_by_id,
    get_leave_balance_by_type,
    get_leave_balances_by_employee_and_year,
)


def test_seed_idempotency_and_e102_balances(db_session: Session) -> None:
    """Seeding is idempotent and creates expected E102 annual and sick leave records."""
    first = seed_employees(db_session)
    assert first.employees_inserted == 5
    assert first.balances_inserted == 10

    second = seed_employees(db_session)
    assert second.employees_inserted == 0
    assert second.employees_unchanged == 5
    assert second.balances_inserted == 0
    assert second.balances_unchanged == 10

    assert db_session.scalar(select(func.count(Employee.employee_id))) == 5
    assert db_session.scalar(select(func.count(LeaveBalance.id))) == 10

    annual = get_leave_balance_by_type(db_session, "E102", 2026, LeaveType.annual)
    assert annual.entitled_days == Decimal("18.00")
    assert annual.used_days == Decimal("7.00")
    assert annual.remaining_days == Decimal("11.00")

    sick = get_leave_balance_by_type(db_session, "E102", 2026, "sick")
    assert sick.entitled_days == Decimal("10.00")
    assert sick.used_days == Decimal("2.00")
    assert sick.remaining_days == Decimal("8.00")


def test_employee_lookup_and_unknown_employee(db_session: Session) -> None:
    """Employee lookup normalizes IDs and raises explicit errors for unknown or blank IDs."""
    seed_employees(db_session)

    emp = get_employee_by_id(db_session, " e102 ")
    assert emp.employee_id == "E102"
    assert emp.name == "Priya Nair"
    assert emp.department == "Product"
    assert emp.employment_type == "full_time"

    with pytest.raises(EmployeeNotFoundError):
        get_employee_by_id(db_session, "E999")

    with pytest.raises(InvalidEmployeeQueryError):
        get_employee_by_id(db_session, "   ")


def test_leave_balances_by_year_and_fractional_calculations(db_session: Session) -> None:
    """Service returns all leave types for a year and computes fractional remaining days."""
    seed_employees(db_session)

    balances_e101 = get_leave_balances_by_employee_and_year(db_session, "E101", 2026)
    assert [b.leave_type for b in balances_e101] == [LeaveType.annual, LeaveType.sick]
    assert balances_e101[0].entitled_days == Decimal("18.00")
    assert balances_e101[0].used_days == Decimal("4.50")
    assert balances_e101[0].remaining_days == Decimal("13.50")

    part_time_annual = get_leave_balance_by_type(db_session, "E104", 2026, LeaveType.annual)
    assert part_time_annual.entitled_days == Decimal("9.00")
    assert part_time_annual.used_days == Decimal("1.50")
    assert part_time_annual.remaining_days == Decimal("7.50")

    assert calculate_remaining_days(Decimal("12.50"), Decimal("3.25")) == Decimal("9.25")
    with pytest.raises(InvalidEmployeeQueryError):
        calculate_remaining_days(Decimal("5.00"), Decimal("6.00"))


def test_missing_year_or_invalid_leave_type(db_session: Session) -> None:
    """Missing year or unsupported leave type raises explicit domain errors."""
    seed_employees(db_session)

    with pytest.raises(LeaveBalanceNotFoundError):
        get_leave_balances_by_employee_and_year(db_session, "E102", 2025)

    with pytest.raises(LeaveBalanceNotFoundError):
        get_leave_balance_by_type(db_session, "E102", 2025, LeaveType.annual)

    with pytest.raises(EmployeeNotFoundError):
        get_leave_balances_by_employee_and_year(db_session, "E999", 2026)

    with pytest.raises(InvalidEmployeeQueryError):
        get_leave_balance_by_type(db_session, "E102", 2026, "parental")

    with pytest.raises(InvalidEmployeeQueryError):
        get_leave_balances_by_employee_and_year(db_session, "E102", 1999)


def test_database_constraints_enforced(db_session: Session) -> None:
    """PostgreSQL enforces unique, non-negative, used<=entitled, and FK constraints."""
    seed_employees(db_session)

    # Duplicate (employee_id, year, leave_type)
    db_session.add(
        LeaveBalance(
            employee_id="E102",
            year=2026,
            leave_type=LeaveType.annual,
            entitled_days=Decimal("18.00"),
            used_days=Decimal("1.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    # Negative used_days
    db_session.add(
        LeaveBalance(
            employee_id="E102",
            year=2027,
            leave_type=LeaveType.annual,
            entitled_days=Decimal("18.00"),
            used_days=Decimal("-1.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    # used_days > entitled_days
    db_session.add(
        LeaveBalance(
            employee_id="E102",
            year=2027,
            leave_type=LeaveType.annual,
            entitled_days=Decimal("10.00"),
            used_days=Decimal("11.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    # Foreign key violation for nonexistent employee_id
    db_session.add(
        LeaveBalance(
            employee_id="E999",
            year=2026,
            leave_type=LeaveType.annual,
            entitled_days=Decimal("18.00"),
            used_days=Decimal("0.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
