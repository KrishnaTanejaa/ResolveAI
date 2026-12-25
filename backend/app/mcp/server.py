"""Read-only Employee MCP server using FastMCP and stdio transport.

All application logs are directed to stderr so stdout remains exclusively
reserved for MCP JSON-RPC protocol frames.
"""

import logging
import sys
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.services.employee_service import (
    EmployeeNotFoundError,
    InvalidEmployeeQueryError,
    LeaveBalanceNotFoundError,
)
from app.services.employee_service import (
    get_employee_by_id as fetch_employee_by_id,
)
from app.services.employee_service import (
    get_leave_balance_by_type as fetch_leave_balance_by_type,
)

settings = get_settings()
configure_logging(settings.log_level, stream=sys.stderr)
logger = logging.getLogger(__name__)

mcp = FastMCP("resolveai-employee-mcp")


@mcp.tool()
def get_leave_balance(
    employee_id: str,
    year: int,
    leave_type: Literal["annual", "sick"],
) -> dict[str, Any]:
    """Retrieve an employee's annual or sick leave balance for a calendar year."""
    try:
        with SessionLocal() as db:
            balance = fetch_leave_balance_by_type(
                db=db,
                employee_id=employee_id,
                year=year,
                leave_type=leave_type,
            )
    except (InvalidEmployeeQueryError, EmployeeNotFoundError, LeaveBalanceNotFoundError) as exc:
        raise ValueError(str(exc)) from exc
    except SQLAlchemyError as exc:
        logger.error("Database error in get_leave_balance: %s", type(exc).__name__)
        raise RuntimeError("Database error while querying leave balance.") from exc

    return {
        "employee_id": balance.employee_id,
        "year": balance.year,
        "leave_type": balance.leave_type.value,
        "entitled_days": float(balance.entitled_days),
        "used_days": float(balance.used_days),
        "remaining_days": float(balance.remaining_days),
    }


@mcp.tool()
def get_employee_details(employee_id: str) -> dict[str, Any]:
    """Retrieve minimal non-PII employee details (ID, department, employment type)."""
    try:
        with SessionLocal() as db:
            employee = fetch_employee_by_id(db=db, employee_id=employee_id)
    except (InvalidEmployeeQueryError, EmployeeNotFoundError) as exc:
        raise ValueError(str(exc)) from exc
    except SQLAlchemyError as exc:
        logger.error("Database error in get_employee_details: %s", type(exc).__name__)
        raise RuntimeError("Database error while querying employee details.") from exc

    return {
        "employee_id": employee.employee_id,
        "department": employee.department,
        "employment_type": employee.employment_type,
    }


def main() -> None:
    """Run the Employee MCP server over stdio."""
    logger.info("Starting ResolveAI Employee MCP server (stdio)")
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
