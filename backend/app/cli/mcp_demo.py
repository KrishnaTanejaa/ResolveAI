"""CLI demonstration command for the ResolveAI Employee MCP server and client."""

import asyncio
import json

from app.mcp.client import EmployeeMCPClient


async def _run_demo() -> None:
    async with EmployeeMCPClient() as client:
        tools = await client.list_tools()
        print("Discovered MCP tools:")
        for tool in tools:
            print(f"- {tool['name']}: {tool['description']}")

        result = await client.get_leave_balance(
            employee_id="E102",
            year=2026,
            leave_type="annual",
        )
        print("\nget_leave_balance(E102, 2026, annual) result:")
        print(json.dumps(result, indent=2))


def main() -> None:
    """Start the MCP server over stdio, discover tools, query E102, and close cleanly."""
    asyncio.run(_run_demo())


if __name__ == "__main__":
    main()
