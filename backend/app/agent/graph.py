"""Compiled LangGraph workflow orchestrating policy RAG and employee MCP tools."""

import logging
from collections.abc import Callable
from typing import Any

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.agent.router import ALLOWED_MCP_TOOLS, route_question
from app.agent.state import AgentState, RouteName
from app.mcp.client import EmployeeMCPClient, MCPClientError, MCPToolError
from app.services.llm_service import LLMProvider
from app.services.rag_service import INSUFFICIENT_CONTEXT_MESSAGE, RAGResult, RAGService

logger = logging.getLogger(__name__)

OUT_OF_SCOPE_MESSAGE = (
    "I can only help with ResolveAI HR/IT policies and employee leave or profile queries. "
    "This question is outside my supported scope."
)

DEFAULT_CLARIFICATION_MESSAGE = (
    "Could you please clarify your request? For employee queries, include a valid "
    "employee ID (e.g., E102) and, for leave balances, specify 'annual' or 'sick' leave."
)


def _format_mcp_answer(
    mcp_tool: str | None,
    mcp_result: dict[str, Any],
    year_assumed: bool,
) -> str:
    """Format a grounded response directly from validated MCP tool output."""
    if mcp_tool == "get_leave_balance":
        emp_id = mcp_result["employee_id"]
        leave_type = mcp_result["leave_type"]
        year = mcp_result["year"]
        entitled = mcp_result["entitled_days"]
        used = mcp_result["used_days"]
        remaining = mcp_result["remaining_days"]
        assumption_note = f" (assuming current calendar year {year})" if year_assumed else ""
        return (
            f"Employee {emp_id} has {remaining:g} remaining {leave_type} leave days "
            f"for {year}{assumption_note} ({entitled:g} entitled, {used:g} used)."
        )

    if mcp_tool == "get_employee_details":
        emp_id = mcp_result["employee_id"]
        department = mcp_result["department"]
        employment_type = mcp_result["employment_type"]
        return (
            f"Employee {emp_id} works in the {department} department "
            f"({employment_type})."
        )

    return "Retrieved employee record successfully."


class ResolveAIAgent:
    """Compiled LangGraph agent coordinating RAG, MCP tools, clarification, and refusal."""

    def __init__(
        self,
        db: Session,
        rag_service: RAGService,
        llm_provider: LLMProvider,
        mcp_client_factory: Callable[[], EmployeeMCPClient] | None = None,
    ) -> None:
        self.db = db
        self.rag_service = rag_service
        self.llm_provider = llm_provider
        self.mcp_client_factory = mcp_client_factory or EmployeeMCPClient
        self._graph = self._compile_graph()

    def _compile_graph(self):
        builder = StateGraph(AgentState)

        builder.add_node("route", self._route_node)
        builder.add_node("run_rag", self._rag_node)
        builder.add_node("run_mcp", self._mcp_node)
        builder.add_node("run_combined", self._combined_node)
        builder.add_node("handle_clarification", self._clarification_node)
        builder.add_node("handle_refusal", self._refusal_node)
        builder.add_node("synthesize", self._synthesize_node)

        builder.add_edge(START, "route")
        builder.add_conditional_edges(
            "route",
            self._select_route,
            {
                "policy_rag": "run_rag",
                "employee_mcp": "run_mcp",
                "combined": "run_combined",
                "clarification": "handle_clarification",
                "out_of_scope": "handle_refusal",
            },
        )
        builder.add_edge("run_rag", "synthesize")
        builder.add_edge("run_mcp", "synthesize")
        builder.add_edge("run_combined", "synthesize")
        builder.add_edge("handle_clarification", END)
        builder.add_edge("handle_refusal", END)
        builder.add_edge("synthesize", END)

        return builder.compile()

    def _route_node(self, state: AgentState) -> dict[str, Any]:
        decision, year_assumed = route_question(
            llm_provider=self.llm_provider,
            question=state["question"],
        )
        logger.info("Agent routed question to route=%s tool=%s", decision.route, decision.mcp_tool)
        return {
            "route": decision.route,
            "policy_query": decision.policy_query,
            "employee_id": decision.employee_id,
            "year": decision.year,
            "year_assumed": year_assumed,
            "leave_type": decision.leave_type,
            "mcp_tool": decision.mcp_tool,
            "clarification_message": decision.clarification_message,
        }

    @staticmethod
    def _select_route(state: AgentState) -> RouteName:
        return state["route"]

    def _rag_node(self, state: AgentState) -> dict[str, Any]:
        result = self.rag_service.answer_question(db=self.db, question=state["question"])
        return {"policy_result": result}

    async def _invoke_mcp(self, state: AgentState) -> dict[str, Any]:
        tool_name = state.get("mcp_tool")
        employee_id = state.get("employee_id")
        if not tool_name or tool_name not in ALLOWED_MCP_TOOLS or not employee_id:
            return {"mcp_result": None, "mcp_error": "Invalid or disallowed MCP tool request."}

        arguments: dict[str, Any] = {"employee_id": employee_id}
        if tool_name == "get_leave_balance":
            arguments["year"] = state.get("year")
            arguments["leave_type"] = state.get("leave_type")

        try:
            async with self.mcp_client_factory() as client:
                discovered = await client.list_tools()
                discovered_names = {t["name"] for t in discovered}
                if tool_name not in discovered_names:
                    return {
                        "mcp_result": None,
                        "mcp_error": (
                            f"Requested tool '{tool_name}' is not available on MCP server."
                        ),
                    }
                result = await client.call_tool(tool_name, arguments)
                return {"mcp_result": result, "mcp_error": None}
        except MCPToolError as exc:
            logger.warning("MCP tool '%s' returned an error: %s", tool_name, exc)
            return {"mcp_result": None, "mcp_error": str(exc)}
        except MCPClientError as exc:
            logger.warning("MCP client failure for tool '%s': %s", tool_name, exc)
            return {
                "mcp_result": None,
                "mcp_error": "Employee data service is temporarily unavailable via MCP.",
            }

    async def _mcp_node(self, state: AgentState) -> dict[str, Any]:
        return await self._invoke_mcp(state)

    async def _combined_node(self, state: AgentState) -> dict[str, Any]:
        policy_question = (state.get("policy_query") or "").strip() or state["question"]
        policy_result = self.rag_service.answer_question(db=self.db, question=policy_question)
        mcp_outcome = await self._invoke_mcp(state)
        return {
            "policy_result": policy_result,
            **mcp_outcome,
        }

    def _clarification_node(self, state: AgentState) -> dict[str, Any]:
        message = state.get("clarification_message") or DEFAULT_CLARIFICATION_MESSAGE
        return {
            "answer": message,
            "status": "clarification_needed",
            "citations": [],
            "route_used": "clarification",
            "tools_used": [],
        }

    def _refusal_node(self, state: AgentState) -> dict[str, Any]:
        return {
            "answer": OUT_OF_SCOPE_MESSAGE,
            "status": "out_of_scope",
            "citations": [],
            "route_used": "refusal",
            "tools_used": [],
        }

    def _synthesize_node(self, state: AgentState) -> dict[str, Any]:
        route = state["route"]
        policy_result: RAGResult | None = state.get("policy_result")
        mcp_result = state.get("mcp_result")
        mcp_error = state.get("mcp_error")
        mcp_tool = state.get("mcp_tool")
        year_assumed = bool(state.get("year_assumed", False))

        if route == "policy_rag":
            assert policy_result is not None
            return {
                "answer": policy_result.answer,
                "status": policy_result.status,
                "citations": policy_result.citations,
                "route_used": "rag",
                "tools_used": ["policy_rag"],
            }

        if route == "employee_mcp":
            if mcp_error or mcp_result is None:
                return {
                    "answer": mcp_error or "Unable to retrieve the requested employee record.",
                    "status": "insufficient_context",
                    "citations": [],
                    "route_used": "mcp",
                    "tools_used": [],
                }
            return {
                "answer": _format_mcp_answer(mcp_tool, mcp_result, year_assumed),
                "status": "answered",
                "citations": [],
                "route_used": "mcp",
                "tools_used": [f"mcp:{mcp_tool}"],
            }

        # Combined policy RAG + employee MCP
        tools_used: list[str] = ["policy_rag"]
        citations = policy_result.citations if policy_result else []
        policy_text = (
            policy_result.answer
            if policy_result and policy_result.status == "answered"
            else INSUFFICIENT_CONTEXT_MESSAGE
        )

        if mcp_result is not None and not mcp_error:
            mcp_text = _format_mcp_answer(mcp_tool, mcp_result, year_assumed)
            tools_used.append(f"mcp:{mcp_tool}")
        else:
            mcp_text = mcp_error or "Unable to retrieve the requested employee record."

        combined_answer = (
            f"Policy Information: {policy_text}\n\n"
            f"Employee Record (MCP): {mcp_text}"
        )
        final_status = (
            "answered"
            if (policy_result and policy_result.status == "answered") or mcp_result is not None
            else "insufficient_context"
        )
        return {
            "answer": combined_answer,
            "status": final_status,
            "citations": citations,
            "route_used": "both",
            "tools_used": tools_used,
        }

    async def ainvoke(self, question: str) -> AgentState:
        """Execute the compiled LangGraph workflow for a user question."""
        return await self._graph.ainvoke({"question": question})
