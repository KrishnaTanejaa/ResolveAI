"""Compiled LangGraph workflow orchestrating policy RAG and employee MCP tools."""

import logging
import time
import uuid
from collections.abc import Callable
from typing import Any, Literal

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.agent.router import ALLOWED_MCP_TOOLS, route_question
from app.agent.state import AgentState, RouteName
from app.mcp.client import EmployeeMCPClient, MCPClientError, MCPToolError
from app.security.input_guardrail import SAFE_BLOCKED_MESSAGE, InputGuardrail
from app.security.output_guardrail import OutputGuardrail
from app.services.llm_service import (
    LLMProvider,
    get_llm_request_metrics,
    reset_llm_request_metrics,
)
from app.services.rag_service import INSUFFICIENT_CONTEXT_MESSAGE, RAGResult, RAGService
from app.services.ticket_draft_service import DraftValidationError, create_ticket_draft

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
        input_guardrail: InputGuardrail | None = None,
        output_guardrail: OutputGuardrail | None = None,
    ) -> None:
        self.db = db
        self.rag_service = rag_service
        self.llm_provider = llm_provider
        self.mcp_client_factory = mcp_client_factory or EmployeeMCPClient
        self.input_guardrail = input_guardrail or InputGuardrail(llm_provider=llm_provider)
        self.output_guardrail = output_guardrail or OutputGuardrail()
        self._graph = self._compile_graph()

    def _compile_graph(self):
        builder = StateGraph(AgentState)

        builder.add_node("input_guardrail", self._input_guardrail_node)
        builder.add_node("handle_blocked", self._blocked_node)
        builder.add_node("route", self._route_node)
        builder.add_node("run_rag", self._rag_node)
        builder.add_node("run_mcp", self._mcp_node)
        builder.add_node("run_combined", self._combined_node)
        builder.add_node("prepare_ticket_draft", self._prepare_ticket_draft_node)
        builder.add_node("handle_clarification", self._clarification_node)
        builder.add_node("handle_refusal", self._refusal_node)
        builder.add_node("synthesize", self._synthesize_node)
        builder.add_node("output_guardrail", self._output_guardrail_node)

        builder.add_edge(START, "input_guardrail")
        builder.add_conditional_edges(
            "input_guardrail",
            self._check_input_guardrail,
            {
                "allowed": "route",
                "blocked": "handle_blocked",
            },
        )
        builder.add_conditional_edges(
            "route",
            self._select_route,
            {
                "policy_rag": "run_rag",
                "employee_mcp": "run_mcp",
                "combined": "run_combined",
                "create_ticket": "prepare_ticket_draft",
                "clarification": "handle_clarification",
                "out_of_scope": "handle_refusal",
            },
        )
        builder.add_edge("run_rag", "synthesize")
        builder.add_edge("run_mcp", "synthesize")
        builder.add_edge("run_combined", "synthesize")
        builder.add_edge("prepare_ticket_draft", "output_guardrail")
        builder.add_edge("handle_blocked", "output_guardrail")
        builder.add_edge("handle_clarification", "output_guardrail")
        builder.add_edge("handle_refusal", "output_guardrail")
        builder.add_edge("synthesize", "output_guardrail")
        builder.add_edge("output_guardrail", END)

        return builder.compile()

    def _input_guardrail_node(self, state: AgentState) -> dict[str, Any]:
        decision = self.input_guardrail.evaluate(state["question"])
        timings = dict(state.get("timings_ms", {}))
        timings["input_guardrail_deterministic_ms"] = decision.deterministic_ms
        if decision.semantic_ms > 0.0:
            timings["input_guardrail_semantic_ms"] = decision.semantic_ms
        return {
            "guardrail_allowed": decision.allowed,
            "guardrail_category": decision.category,
            "guardrail_message": decision.message,
            "timings_ms": timings,
        }

    @staticmethod
    def _check_input_guardrail(state: AgentState) -> Literal["allowed", "blocked"]:
        return "allowed" if state.get("guardrail_allowed") else "blocked"

    def _blocked_node(self, state: AgentState) -> dict[str, Any]:
        return {
            "answer": state.get("guardrail_message") or SAFE_BLOCKED_MESSAGE,
            "status": "blocked",
            "citations": [],
            "route_used": "blocked",
            "tools_used": [],
        }

    def _output_guardrail_node(self, state: AgentState) -> dict[str, Any]:
        out_start = time.perf_counter()
        answer_res = self.output_guardrail.redact_text(state.get("answer", ""))
        clean_citations, cit_redactions = self.output_guardrail.redact_citations(
            state.get("citations", [])
        )
        combined_redactions: list[str] = []
        for cat in answer_res.redactions_applied + cit_redactions:
            if cat not in combined_redactions:
                combined_redactions.append(cat)
        timings = dict(state.get("timings_ms", {}))
        timings["output_guardrail_ms"] = round((time.perf_counter() - out_start) * 1000.0, 2)
        return {
            "answer": answer_res.text,
            "citations": clean_citations,
            "redactions_applied": combined_redactions,
            "timings_ms": timings,
        }

    def _route_node(self, state: AgentState) -> dict[str, Any]:
        route_start = time.perf_counter()
        decision, year_assumed = route_question(
            llm_provider=self.llm_provider,
            question=state["question"],
        )
        timings = dict(state.get("timings_ms", {}))
        timings["route_ms"] = round((time.perf_counter() - route_start) * 1000.0, 2)
        logger.info(
            "request_id=%s routed route=%s tool=%s route_ms=%.2f",
            state.get("request_id", "unknown"),
            decision.route,
            decision.mcp_tool,
            timings["route_ms"],
        )
        return {
            "route": decision.route,
            "policy_query": decision.policy_query,
            "employee_id": decision.employee_id,
            "year": decision.year,
            "year_assumed": year_assumed,
            "leave_type": decision.leave_type,
            "mcp_tool": decision.mcp_tool,
            "ticket_title": decision.ticket_title,
            "ticket_description": decision.ticket_description,
            "ticket_category": decision.ticket_category,
            "ticket_priority": decision.ticket_priority,
            "clarification_message": decision.clarification_message,
            "timings_ms": timings,
        }

    def _prepare_ticket_draft_node(self, state: AgentState) -> dict[str, Any]:
        draft_start = time.perf_counter()
        session_id = state.get("session_id") or uuid.uuid4().hex
        try:
            draft = create_ticket_draft(
                db=self.db,
                session_id=session_id,
                title=state.get("ticket_title") or "",
                description=state.get("ticket_description") or "",
                category=state.get("ticket_category"),
                priority=state.get("ticket_priority"),
            )
        except DraftValidationError as exc:
            return {
                "answer": str(exc),
                "status": "clarification_needed",
                "citations": [],
                "route_used": "clarification",
                "tools_used": [],
            }

        timings = dict(state.get("timings_ms", {}))
        timings["ticket_draft_ms"] = round((time.perf_counter() - draft_start) * 1000.0, 2)
        return {
            "answer": (
                f'I prepared a support ticket draft ("{draft.title}") for your review. '
                "Confirm to create the ticket or cancel."
            ),
            "status": "confirmation_required",
            "citations": [],
            "route_used": "ticket_draft",
            "tools_used": ["ticket_draft"],
            "ticket_draft": {
                "draft_id": str(draft.id),
                "session_id": draft.session_id,
                "title": draft.title,
                "description": draft.description,
                "category": draft.category,
                "priority": draft.priority,
                "status": draft.status.value,
                "expires_at": draft.expires_at.isoformat(),
            },
            "timings_ms": timings,
        }

    @staticmethod
    def _select_route(state: AgentState) -> RouteName:
        return state["route"]

    def _rag_node(self, state: AgentState) -> dict[str, Any]:
        result = self.rag_service.answer_question(db=self.db, question=state["question"])
        timings = dict(state.get("timings_ms", {}))
        timings.update(result.timings_ms)
        return {"policy_result": result, "timings_ms": timings}

    async def _invoke_mcp(self, state: AgentState) -> dict[str, Any]:
        tool_name = state.get("mcp_tool")
        employee_id = state.get("employee_id")
        if not tool_name or tool_name not in ALLOWED_MCP_TOOLS or not employee_id:
            return {"mcp_result": None, "mcp_error": "Invalid or disallowed MCP tool request."}

        arguments: dict[str, Any] = {"employee_id": employee_id}
        if tool_name == "get_leave_balance":
            arguments["year"] = state.get("year")
            arguments["leave_type"] = state.get("leave_type")

        mcp_start = time.perf_counter()
        try:
            async with self.mcp_client_factory() as client:
                discovered = await client.list_tools()
                discovered_names = {t["name"] for t in discovered}
                if tool_name not in discovered_names:
                    mcp_ms = round((time.perf_counter() - mcp_start) * 1000.0, 2)
                    return {
                        "mcp_result": None,
                        "mcp_error": (
                            f"Requested tool '{tool_name}' is not available on MCP server."
                        ),
                        "mcp_ms": mcp_ms,
                    }
                result = await client.call_tool(tool_name, arguments)
                mcp_ms = round((time.perf_counter() - mcp_start) * 1000.0, 2)
                return {"mcp_result": result, "mcp_error": None, "mcp_ms": mcp_ms}
        except MCPToolError as exc:
            mcp_ms = round((time.perf_counter() - mcp_start) * 1000.0, 2)
            logger.warning("MCP tool '%s' returned an error: %s", tool_name, exc)
            return {"mcp_result": None, "mcp_error": str(exc), "mcp_ms": mcp_ms}
        except MCPClientError as exc:
            mcp_ms = round((time.perf_counter() - mcp_start) * 1000.0, 2)
            logger.warning("MCP client failure for tool '%s': %s", tool_name, exc)
            return {
                "mcp_result": None,
                "mcp_error": "Employee data service is temporarily unavailable via MCP.",
                "mcp_ms": mcp_ms,
            }

    async def _mcp_node(self, state: AgentState) -> dict[str, Any]:
        outcome = await self._invoke_mcp(state)
        timings = dict(state.get("timings_ms", {}))
        if "mcp_ms" in outcome:
            timings["mcp_ms"] = outcome.pop("mcp_ms")
        return {**outcome, "timings_ms": timings}

    async def _combined_node(self, state: AgentState) -> dict[str, Any]:
        policy_question = (state.get("policy_query") or "").strip() or state["question"]
        policy_result = self.rag_service.answer_question(db=self.db, question=policy_question)
        mcp_outcome = await self._invoke_mcp(state)
        timings = dict(state.get("timings_ms", {}))
        timings.update(policy_result.timings_ms)
        if "mcp_ms" in mcp_outcome:
            timings["mcp_ms"] = mcp_outcome.pop("mcp_ms")
        return {
            "policy_result": policy_result,
            **mcp_outcome,
            "timings_ms": timings,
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

    async def ainvoke(self, question: str, session_id: str | None = None) -> AgentState:
        """Execute the compiled LangGraph workflow and record stage-wise timings."""
        request_id = uuid.uuid4().hex[:12]
        resolved_session = (session_id or "").strip() or uuid.uuid4().hex
        total_start = time.perf_counter()
        metrics_token = reset_llm_request_metrics()
        try:
            final_state = await self._graph.ainvoke(
                {
                    "question": question,
                    "session_id": resolved_session,
                    "request_id": request_id,
                    "timings_ms": {},
                }
            )
            llm_metrics = get_llm_request_metrics()
        finally:
            from app.services.llm_service import _llm_metrics_var

            _llm_metrics_var.reset(metrics_token)

        timings = dict(final_state.get("timings_ms", {}))
        timings["total_ms"] = round((time.perf_counter() - total_start) * 1000.0, 2)
        final_state["timings_ms"] = timings
        final_state["llm_calls"] = llm_metrics.get("llm_calls", 0)
        final_state["llm_retries"] = llm_metrics.get("llm_retries", 0)
        logger.info(
            "request_id=%s completed status=%s route_used=%s llm_calls=%d llm_retries=%d "
            "timings_ms=%s",
            request_id,
            final_state.get("status"),
            final_state.get("route_used"),
            final_state["llm_calls"],
            final_state["llm_retries"],
            timings,
        )
        return final_state
