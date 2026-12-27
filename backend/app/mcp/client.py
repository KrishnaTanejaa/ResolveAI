"""Reusable async MCP client over stdio for ResolveAI employee tools."""

import asyncio
import json
import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPClientError(Exception):
    """Raised when the MCP client fails to connect, initialize, or communicate."""


class MCPToolError(MCPClientError):
    """Raised when an invoked MCP tool returns an error result."""


class EmployeeMCPClient:
    """Async MCP client managing a stdio subprocess session for employee tools."""

    def __init__(
        self,
        server_command: str | None = None,
        server_args: list[str] | None = None,
        env: dict[str, str] | None = None,
        cwd: Path | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        self.server_command = server_command or sys.executable
        self.server_args = server_args if server_args is not None else ["-m", "app.mcp.server"]
        self.env = env
        self.cwd = cwd
        self.timeout_seconds = timeout_seconds
        self._exit_stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None

    async def __aenter__(self) -> "EmployeeMCPClient":
        merged_env = os.environ.copy()
        if self.env:
            merged_env.update(self.env)

        params = StdioServerParameters(
            command=self.server_command,
            args=self.server_args,
            env=merged_env,
            cwd=str(self.cwd) if self.cwd is not None else None,
        )

        stack = AsyncExitStack()
        try:
            read_stream, write_stream = await asyncio.wait_for(
                stack.enter_async_context(stdio_client(params)),
                timeout=self.timeout_seconds,
            )
            session = await stack.enter_async_context(
                ClientSession(read_stream, write_stream)
            )
            await asyncio.wait_for(session.initialize(), timeout=self.timeout_seconds)
        except Exception as exc:
            await stack.aclose()
            if isinstance(exc, TimeoutError):
                raise MCPClientError("Timed out initializing MCP server session.") from exc
            raise MCPClientError(
                f"Failed to initialize MCP server session: {type(exc).__name__}"
            ) from exc

        self._exit_stack = stack
        self._session = session
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._session = None
        if self._exit_stack is not None:
            await self._exit_stack.aclose()
            self._exit_stack = None

    def _require_session(self) -> ClientSession:
        if self._session is None:
            raise MCPClientError("MCP client session is not connected. Use 'async with'.")
        return self._session

    async def list_tools(self) -> list[dict[str, Any]]:
        """Discover available MCP tools via tools/list."""
        session = self._require_session()
        try:
            result = await asyncio.wait_for(
                session.list_tools(),
                timeout=self.timeout_seconds,
            )
        except TimeoutError as exc:
            raise MCPClientError("Timed out listing MCP tools.") from exc
        except Exception as exc:
            raise MCPClientError(f"Failed to list MCP tools: {type(exc).__name__}") from exc

        return [
            {
                "name": tool.name,
                "description": tool.description or "",
                "inputSchema": tool.inputSchema,
            }
            for tool in result.tools
        ]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Invoke an MCP tool via tools/call and return its structured dictionary result."""
        session = self._require_session()
        try:
            result = await asyncio.wait_for(
                session.call_tool(name, arguments=arguments),
                timeout=self.timeout_seconds,
            )
        except TimeoutError as exc:
            raise MCPClientError(f"Timed out calling MCP tool '{name}'.") from exc
        except Exception as exc:
            raise MCPClientError(f"Failed calling MCP tool '{name}': {type(exc).__name__}") from exc

        if result.isError:
            message = self._extract_text(result) or f"MCP tool '{name}' returned an error."
            raise MCPToolError(message)

        structured = getattr(result, "structuredContent", None)
        if isinstance(structured, dict):
            return structured

        text = self._extract_text(result)
        if not text:
            raise MCPClientError(f"MCP tool '{name}' returned an empty result.")
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise MCPClientError(f"MCP tool '{name}' returned non-JSON content.") from exc
        if not isinstance(parsed, dict):
            raise MCPClientError(f"MCP tool '{name}' returned unexpected payload type.")
        return parsed

    @staticmethod
    def _extract_text(result: Any) -> str:
        parts: list[str] = []
        for item in getattr(result, "content", []) or []:
            text = getattr(item, "text", None)
            if isinstance(text, str) and text.strip():
                parts.append(text.strip())
        return "\n".join(parts)

    async def get_leave_balance(
        self,
        employee_id: str,
        year: int,
        leave_type: str,
    ) -> dict[str, Any]:
        """Invoke the get_leave_balance MCP tool."""
        return await self.call_tool(
            "get_leave_balance",
            {"employee_id": employee_id, "year": year, "leave_type": leave_type},
        )

    async def get_employee_details(self, employee_id: str) -> dict[str, Any]:
        """Invoke the get_employee_details MCP tool."""
        return await self.call_tool(
            "get_employee_details",
            {"employee_id": employee_id},
        )

    async def create_ticket(self, draft_id: str, session_id: str) -> dict[str, Any]:
        """Invoke the guarded create_ticket MCP tool for a server-approved draft."""
        return await self.call_tool(
            "create_ticket",
            {"draft_id": draft_id, "session_id": session_id},
        )
