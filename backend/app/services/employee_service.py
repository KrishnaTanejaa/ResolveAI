"""Typed service layer for employee profile and leave balance queries."""

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.employee import Employee, LeaveBalance, LeaveType


class InvalidEmployeeQueryError(ValueError):
    """Raised when an employee or leave query parameter is invalid."""


class EmployeeNotFoundError(ValueError):
    """Raised when no employee matches the supplied employee_id."""


class LeaveBalanceNotFoundError(ValueError):
    """Raised when no leave balance exists for the requested employee, year, or type."""


@dataclass(frozen=True)
class EmployeeInfo:
    """Read-only employee profile projection."""

    employee_id: str
    name: str
    department: str
    employment_type: str


@dataclass(frozen=True)
class LeaveBalanceInfo:
    """Read-only leave balance projection with dynamically calculated remaining_days."""

    employee_id: str
    year: int
    leave_type: LeaveType
    entitled_days: Decimal
    used_days: Decimal
    remaining_days: Decimal


def _normalize_employee_id(employee_id: str) -> str:
    if not isinstance(employee_id, str):
        raise InvalidEmployeeQueryError("employee_id must be a string.")
    cleaned = employee_id.strip().upper()
    if not cleaned:
        raise InvalidEmployeeQueryError("employee_id must not be blank.")
    return cleaned


def _validate_year(year: int) -> int:
    if not isinstance(year, int) or isinstance(year, bool) or year < 2000 or year > 2100:
        raise InvalidEmployeeQueryError("year must be an integer between 2000 and 2100.")
    return year


def _normalize_leave_type(leave_type: LeaveType | str) -> LeaveType:
    if isinstance(leave_type, LeaveType):
        return leave_type
    if not isinstance(leave_type, str) or not leave_type.strip():
        raise InvalidEmployeeQueryError("leave_type must be 'annual' or 'sick'.")
    try:
        return LeaveType(leave_type.strip().lower())
    except ValueError as exc:
        raise InvalidEmployeeQueryError(
            f"Unsupported leave_type '{leave_type}'. Must be 'annual' or 'sick'."
        ) from exc


def calculate_remaining_days(entitled_days: Decimal, used_days: Decimal) -> Decimal:
    """Calculate remaining leave days as entitled_days - used_days."""
    if entitled_days < Decimal("0") or used_days < Decimal("0"):
        raise InvalidEmployeeQueryError("Leave day values must be non-negative.")
    if used_days > entitled_days:
        raise InvalidEmployeeQueryError("used_days cannot exceed entitled_days.")
    return entitled_days - used_days


def _to_leave_balance_info(row: LeaveBalance) -> LeaveBalanceInfo:
    return LeaveBalanceInfo(
        employee_id=row.employee_id,
        year=row.year,
        leave_type=row.leave_type,
        entitled_days=row.entitled_days,
        used_days=row.used_days,
        remaining_days=calculate_remaining_days(row.entitled_days, row.used_days),
    )


def get_employee_by_id(db: Session, employee_id: str) -> EmployeeInfo:
    """Fetch an employee profile by employee_id."""
    normalized_id = _normalize_employee_id(employee_id)
    stmt = select(Employee).where(Employee.employee_id == normalized_id)
    employee = db.scalar(stmt)
    if employee is None:
        raise EmployeeNotFoundError(f"Employee '{normalized_id}' was not found.")
    return EmployeeInfo(
        employee_id=employee.employee_id,
        name=employee.name,
        department=employee.department,
        employment_type=employee.employment_type,
    )


def get_leave_balances_by_employee_and_year(
    db: Session,
    employee_id: str,
    year: int,
) -> list[LeaveBalanceInfo]:
    """Fetch all leave balances (annual and sick) for an employee in a given year."""
    normalized_id = _normalize_employee_id(employee_id)
    validated_year = _validate_year(year)

    # Ensure unknown employee is distinguished from missing leave year records.
    get_employee_by_id(db, normalized_id)

    stmt = (
        select(LeaveBalance)
        .where(
            LeaveBalance.employee_id == normalized_id,
            LeaveBalance.year == validated_year,
        )
        .order_by(LeaveBalance.leave_type.asc())
    )
    rows = list(db.scalars(stmt).all())
    if not rows:
        raise LeaveBalanceNotFoundError(
            f"No leave balances found for employee '{normalized_id}' in year {validated_year}."
        )
    return [_to_leave_balance_info(row) for row in rows]


def get_leave_balance_by_type(
    db: Session,
    employee_id: str,
    year: int,
    leave_type: LeaveType | str,
) -> LeaveBalanceInfo:
    """Fetch a specific leave type balance for an employee in a given year."""
    normalized_id = _normalize_employee_id(employee_id)
    validated_year = _validate_year(year)
    validated_type = _normalize_leave_type(leave_type)

    get_employee_by_id(db, normalized_id)

    stmt = select(LeaveBalance).where(
        LeaveBalance.employee_id == normalized_id,
        LeaveBalance.year == validated_year,
        LeaveBalance.leave_type == validated_type,
    )
    row = db.scalar(stmt)
    if row is None:
        raise LeaveBalanceNotFoundError(
            f"No '{validated_type.value}' leave balance found for employee "
            f"'{normalized_id}' in year {validated_year}."
        )
    return _to_leave_balance_info(row)
