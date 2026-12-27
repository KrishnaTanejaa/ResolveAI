"""Genuine stdio MCP client-server protocol integration tests."""

import os
import sys
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.mcp.client import EmployeeMCPClient, MCPClientError, MCPToolError
from app.services.employee_seed_service import seed_employees

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _mcp_test_client() -> EmployeeMCPClient:
    # Avoid Windows IPv6 ::1 lookup delay when Docker binds 127.0.0.1:5433.
    db_url = os.environ["DATABASE_URL"].replace("@localhost:", "@127.0.0.1:")
    return EmployeeMCPClient(
        server_command=sys.executable,
        server_args=["-m", "app.mcp.server"],
        env={"DATABASE_URL": db_url},
        cwd=BACKEND_ROOT,
        timeout_seconds=15.0,
    )


@pytest.mark.anyio
async def test_mcp_server_initialization_and_tool_discovery(db_session: Session) -> None:
    """Client connects over stdio, initializes session, and discovers both read-only tools."""
    async with _mcp_test_client() as client:
        tools = await client.list_tools()

    tool_names = {tool["name"] for tool in tools}
    assert tool_names == {"get_leave_balance", "get_employee_details", "create_ticket"}
    for tool in tools:
        assert "inputSchema" in tool
        assert isinstance(tool["inputSchema"], dict)


@pytest.mark.anyio
async def test_mcp_leave_balance_annual_sick_fractional_and_zero(db_session: Session) -> None:
    """MCP get_leave_balance returns accurate annual, sick, fractional, and zero balances."""
    seed_employees(db_session)

    async with _mcp_test_client() as client:
        e102_annual = await client.get_leave_balance("E102", 2026, "annual")
        assert e102_annual == {
            "employee_id": "E102",
            "year": 2026,
            "leave_type": "annual",
            "entitled_days": 18.0,
            "used_days": 7.0,
            "remaining_days": 11.0,
        }

        e102_sick = await client.get_leave_balance("E102", 2026, "sick")
        assert e102_sick == {
            "employee_id": "E102",
            "year": 2026,
            "leave_type": "sick",
            "entitled_days": 10.0,
            "used_days": 2.0,
            "remaining_days": 8.0,
        }

        e101_annual = await client.get_leave_balance("E101", 2026, "annual")
        assert e101_annual["remaining_days"] == 13.5

        e104_annual = await client.get_leave_balance("E104", 2026, "annual")
        assert e104_annual["entitled_days"] == 9.0
        assert e104_annual["used_days"] == 1.5
        assert e104_annual["remaining_days"] == 7.5

        e105_annual = await client.get_leave_balance("E105", 2026, "annual")
        assert e105_annual["remaining_days"] == 0.0


@pytest.mark.anyio
async def test_mcp_employee_details_data_minimization(db_session: Session) -> None:
    """get_employee_details returns only employee_id, department, and employment_type."""
    seed_employees(db_session)

    async with _mcp_test_client() as client:
        details = await client.get_employee_details("e102")

    assert details == {
        "employee_id": "E102",
        "department": "Product",
        "employment_type": "full_time",
    }
    assert "name" not in details


@pytest.mark.anyio
async def test_mcp_error_handling_for_unknown_invalid_and_missing_records(
    db_session: Session,
) -> None:
    """Unknown employees, invalid arguments, and missing years raise MCPToolError."""
    seed_employees(db_session)

    async with _mcp_test_client() as client:
        with pytest.raises(MCPToolError):
            await client.get_leave_balance("E999", 2026, "annual")

        with pytest.raises(MCPToolError):
            await client.get_employee_details("E999")

        with pytest.raises(MCPToolError):
            await client.get_leave_balance("   ", 2026, "annual")

        with pytest.raises(MCPToolError):
            await client.get_leave_balance("E102", 2026, "parental")

        with pytest.raises(MCPToolError):
            await client.get_leave_balance("E102", 1999, "annual")

        with pytest.raises(MCPToolError):
            await client.get_leave_balance("E102", 2025, "annual")


@pytest.mark.anyio
async def test_mcp_client_lifecycle_and_startup_failure() -> None:
    """Client enforces connected state and handles invalid server commands cleanly."""
    unconnected = EmployeeMCPClient()
    with pytest.raises(MCPClientError):
        await unconnected.list_tools()

    broken = EmployeeMCPClient(
        server_command=sys.executable,
        server_args=["-c", "import sys; sys.exit(1)"],
        timeout_seconds=5.0,
    )
    with pytest.raises(MCPClientError):
        async with broken:
            pass
