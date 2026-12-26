"""Typed shared state for the ResolveAI LangGraph workflow."""

from typing import Any, Literal, TypedDict

from app.services.rag_service import CitationItem, RAGResult

RouteName = Literal[
    "policy_rag",
    "employee_mcp",
    "combined",
    "clarification",
    "out_of_scope",
]
RouteUsed = Literal["rag", "mcp", "both", "clarification", "refusal", "blocked"]
AgentStatus = Literal[
    "answered",
    "insufficient_context",
    "clarification_needed",
    "out_of_scope",
    "blocked",
]


class AgentState(TypedDict, total=False):
    """Shared state passed between LangGraph nodes."""

    question: str
    request_id: str
    timings_ms: dict[str, float]
    guardrail_allowed: bool
    guardrail_category: str | None
    guardrail_message: str | None

    route: RouteName
    policy_query: str | None
    employee_id: str | None
    year: int | None
    year_assumed: bool
    leave_type: Literal["annual", "sick"] | None
    mcp_tool: Literal["get_leave_balance", "get_employee_details"] | None
    clarification_message: str | None

    policy_result: RAGResult | None
    mcp_result: dict[str, Any] | None
    mcp_error: str | None

    answer: str
    status: AgentStatus
    citations: list[CitationItem]
    route_used: RouteUsed
    tools_used: list[str]
    redactions_applied: list[str]
    llm_calls: int
    llm_retries: int
