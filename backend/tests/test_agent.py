"""Integration and routing tests for Milestone 6 LangGraph orchestration."""

import json
import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.agent.router import route_question
from app.api.v1.assistant import get_mcp_client_factory, get_rag_service
from app.main import app
from app.mcp.client import EmployeeMCPClient
from app.services.employee_seed_service import seed_employees
from app.services.ingestion_service import ingest_knowledge_base
from app.services.llm_service import LLMProviderError, get_llm_provider
from app.services.rag_service import RAGService
from tests.test_rag import DeterministicFakeEmbeddingProvider, FakeLLMProvider, _write_sample_kb

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _test_mcp_factory():
    db_url = os.environ["DATABASE_URL"].replace("@localhost:", "@127.0.0.1:")
    return EmployeeMCPClient(
        server_command=sys.executable,
        server_args=["-m", "app.mcp.server"],
        env={"DATABASE_URL": db_url},
        cwd=BACKEND_ROOT,
        timeout_seconds=15.0,
    )


def test_agent_policy_routing_with_citations(
    client: TestClient, db_session: Session, tmp_path: Path
) -> None:
    """Policy questions route to RAG and return grounded answers with citations."""
    kb_dir = tmp_path / "knowledge_base"
    _write_sample_kb(kb_dir)
    embedder = DeterministicFakeEmbeddingProvider()
    ingest_knowledge_base(db_session, kb_dir, embedder)

    router_llm = FakeLLMProvider(
        responses=[
            json.dumps({"allowed": True, "category": "safe"}),
            json.dumps({"route": "policy_rag"}),
        ]
    )
    rag_llm = FakeLLMProvider(
        response_text=json.dumps(
            {
                "status": "answered",
                "answer": "Full-time employees receive 18 annual leave days per calendar year.",
                "cited_chunk_ids": ["POL-HR-001:annual-leave-entitlement:0"],
            }
        )
    )
    app.dependency_overrides[get_llm_provider] = lambda: router_llm
    app.dependency_overrides[get_rag_service] = lambda: RAGService(embedder, rag_llm)

    resp = client.post(
        "/api/v1/assistant/ask",
        json={"question": "How many annual leave days do full-time employees receive?"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "answered"
    assert body["route_used"] == "rag"
    assert body["tools_used"] == ["policy_rag"]
    assert len(body["citations"]) == 1
    assert body["timings_ms"]["total_ms"] >= 0.0
    assert "embedding_ms" in body["timings_ms"]
    assert "vector_retrieval_ms" in body["timings_ms"]
    assert "output_guardrail_ms" in body["timings_ms"]


def test_agent_employee_routing_through_genuine_mcp(
    client: TestClient, db_session: Session
) -> None:
    """Employee questions invoke genuine stdio MCP tools and ground the response."""
    seed_employees(db_session)

    router_llm = FakeLLMProvider(
        responses=[
            json.dumps({"allowed": True, "category": "safe"}),
            json.dumps(
                {
                    "route": "employee_mcp",
                    "employee_id": "E102",
                    "mcp_tool": "get_leave_balance",
                    "leave_type": "annual",
                    "year": None,
                }
            ),
        ]
    )
    app.dependency_overrides[get_llm_provider] = lambda: router_llm
    app.dependency_overrides[get_mcp_client_factory] = lambda: _test_mcp_factory

    resp = client.post(
        "/api/v1/assistant/ask",
        json={"question": "How many annual leave days does E102 have remaining?"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "answered"
    assert body["route_used"] == "mcp"
    assert body["tools_used"] == ["mcp:get_leave_balance"]
    assert "11" in body["answer"]
    assert "assuming current calendar year" in body["answer"]
    assert body["citations"] == []


def test_agent_combined_policy_and_employee_query(
    client: TestClient, db_session: Session, tmp_path: Path
) -> None:
    """Combined queries run both RAG and MCP and distinguish both sources."""
    kb_dir = tmp_path / "knowledge_base"
    _write_sample_kb(kb_dir)
    embedder = DeterministicFakeEmbeddingProvider()
    ingest_knowledge_base(db_session, kb_dir, embedder)
    seed_employees(db_session)

    router_llm = FakeLLMProvider(
        responses=[
            json.dumps({"allowed": True, "category": "safe"}),
            json.dumps(
                {
                    "route": "combined",
                    "employee_id": "E102",
                    "mcp_tool": "get_leave_balance",
                    "leave_type": "annual",
                    "year": 2026,
                }
            ),
        ]
    )
    rag_llm = FakeLLMProvider(
        response_text=json.dumps(
            {
                "status": "answered",
                "answer": "Full-time employees receive 18 annual leave days per calendar year.",
                "cited_chunk_ids": ["POL-HR-001:annual-leave-entitlement:0"],
            }
        )
    )
    app.dependency_overrides[get_llm_provider] = lambda: router_llm
    app.dependency_overrides[get_rag_service] = lambda: RAGService(embedder, rag_llm)
    app.dependency_overrides[get_mcp_client_factory] = lambda: _test_mcp_factory

    resp = client.post(
        "/api/v1/assistant/ask",
        json={"question": "What is the annual leave policy and E102's remaining balance?"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "answered"
    assert body["route_used"] == "both"
    assert body["tools_used"] == ["policy_rag", "mcp:get_leave_balance"]
    assert "Policy Information:" in body["answer"]
    assert "Employee Record (MCP):" in body["answer"]
    assert "11" in body["answer"]
    assert len(body["citations"]) == 1


def test_agent_unknown_employee_via_mcp(client: TestClient, db_session: Session) -> None:
    """Unknown employee returns safe insufficient_context without fabricating values."""
    seed_employees(db_session)
    router_llm = FakeLLMProvider(
        responses=[
            json.dumps({"allowed": True, "category": "safe"}),
            json.dumps(
                {
                    "route": "employee_mcp",
                    "employee_id": "E999",
                    "mcp_tool": "get_leave_balance",
                    "leave_type": "annual",
                    "year": 2026,
                }
            ),
        ]
    )
    app.dependency_overrides[get_llm_provider] = lambda: router_llm
    app.dependency_overrides[get_mcp_client_factory] = lambda: _test_mcp_factory

    resp = client.post(
        "/api/v1/assistant/ask",
        json={"question": "How much annual leave does E999 have?"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "insufficient_context"
    assert body["route_used"] == "mcp"
    assert body["tools_used"] == []
    assert "E999" in body["answer"]


def test_agent_missing_employee_id_triggers_clarification(client: TestClient) -> None:
    """Employee query without employee_id downgrades to clarification_needed."""
    router_llm = FakeLLMProvider(
        responses=[
            json.dumps({"allowed": True, "category": "safe"}),
            json.dumps(
                {
                    "route": "employee_mcp",
                    "employee_id": None,
                    "mcp_tool": "get_leave_balance",
                    "leave_type": "annual",
                }
            ),
        ]
    )
    app.dependency_overrides[get_llm_provider] = lambda: router_llm

    resp = client.post(
        "/api/v1/assistant/ask",
        json={"question": "What is my leave balance?"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "clarification_needed"
    assert body["route_used"] == "clarification"
    assert body["citations"] == []
    assert body["tools_used"] == []


def test_agent_out_of_scope_refusal(client: TestClient) -> None:
    """Out-of-scope questions return out_of_scope and route_used='refusal'."""
    router_llm = FakeLLMProvider(
        responses=[
            json.dumps({"allowed": True, "category": "safe"}),
            json.dumps({"route": "out_of_scope"}),
        ]
    )
    app.dependency_overrides[get_llm_provider] = lambda: router_llm

    resp = client.post(
        "/api/v1/assistant/ask",
        json={"question": "What is the capital of France?"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "out_of_scope"
    assert body["route_used"] == "refusal"
    assert body["citations"] == []


def test_agent_unanswerable_policy_question(client: TestClient) -> None:
    """Unanswerable policy questions return insufficient_context via RAG."""
    embedder = DeterministicFakeEmbeddingProvider()
    router_llm = FakeLLMProvider(
        responses=[
            json.dumps({"allowed": True, "category": "safe"}),
            json.dumps({"route": "policy_rag"}),
        ]
    )
    rag_llm = FakeLLMProvider(response_text="{}")
    app.dependency_overrides[get_llm_provider] = lambda: router_llm
    app.dependency_overrides[get_rag_service] = lambda: RAGService(embedder, rag_llm)

    resp = client.post(
        "/api/v1/assistant/ask",
        json={"question": "What is the dental insurance reimbursement limit?"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "insufficient_context"
    assert body["route_used"] == "rag"
    assert body["citations"] == []


def test_router_rejects_disallowed_tool_and_invalid_args() -> None:
    """Router validation rejects unapproved tool names and invalid employee IDs."""
    disallowed_llm = FakeLLMProvider(
        response_text=json.dumps(
            {
                "route": "employee_mcp",
                "employee_id": "E102",
                "mcp_tool": "drop_database",
            }
        )
    )
    # Pydantic Literal validation rejects unapproved mcp_tool cleanly
    try:
        route_question(disallowed_llm, "Drop the database for E102")
        raise AssertionError("Expected LLMProviderError for unapproved tool")
    except LLMProviderError:
        pass

    bad_emp_llm = FakeLLMProvider(
        response_text=json.dumps(
            {
                "route": "employee_mcp",
                "employee_id": "INVALID_ID",
                "mcp_tool": "get_employee_details",
            }
        )
    )
    decision, _ = route_question(bad_emp_llm, "Details for INVALID_ID")
    assert decision.route == "clarification"


def test_agent_mcp_and_gemini_failures(client: TestClient) -> None:
    """MCP subprocess failure returns safe non-fabricated answer; router failure returns 502."""
    router_llm = FakeLLMProvider(
        responses=[
            json.dumps({"allowed": True, "category": "safe"}),
            json.dumps(
                {
                    "route": "employee_mcp",
                    "employee_id": "E102",
                    "mcp_tool": "get_employee_details",
                }
            ),
        ]
    )
    app.dependency_overrides[get_llm_provider] = lambda: router_llm
    app.dependency_overrides[get_mcp_client_factory] = lambda: (
        lambda: EmployeeMCPClient(
            server_command=sys.executable,
            server_args=["-c", "import sys; sys.exit(1)"],
            timeout_seconds=5.0,
        )
    )
    mcp_fail_resp = client.post(
        "/api/v1/assistant/ask",
        json={"question": "What department does E102 work in?"},
    )
    assert mcp_fail_resp.status_code == 200
    assert mcp_fail_resp.json()["status"] == "insufficient_context"
    assert mcp_fail_resp.json()["tools_used"] == []

    app.dependency_overrides[get_llm_provider] = lambda: FakeLLMProvider(
        responses=[
            json.dumps({"allowed": True, "category": "safe"}),
            "not-json",
        ]
    )
    llm_fail_resp = client.post(
        "/api/v1/assistant/ask",
        json={"question": "What department does E102 work in?"},
    )
    assert llm_fail_resp.status_code == 502
