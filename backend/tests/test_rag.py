"""Automated tests for Day 2 HR/IT policy RAG, ingestion, retrieval, and assistant API."""

import json
import math
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.assistant import get_rag_service
from app.main import app
from app.models.knowledge import PolicyChunk, PolicyDocument
from app.services.embedding_service import get_embedding_provider
from app.services.ingestion_service import ingest_knowledge_base, parse_markdown_policy
from app.services.llm_service import GeminiLLMProvider, LLMProviderError, get_llm_provider
from app.services.rag_service import RAGService
from app.services.retrieval_service import retrieve_relevant_chunks


class DeterministicFakeEmbeddingProvider:
    """Deterministic keyword-based 384-dim embedding test double."""

    dimension = 384

    def _encode(self, text: str) -> list[float]:
        lowered = text.lower()
        vec = [0.0] * self.dimension
        # Map distinct HR/IT topics to orthogonal basis dimensions
        if "leave" in lowered or "vacation" in lowered or "sick" in lowered:
            vec[0] += 1.0
        if "vpn" in lowered or "wireguard" in lowered or "dns" in lowered:
            vec[1] += 1.0
        if "password" in lowered or "mfa" in lowered or "sso" in lowered:
            vec[2] += 1.0
        if "remote" in lowered or "hybrid" in lowered:
            vec[3] += 1.0
        if sum(v * v for v in vec) == 0.0:
            vec[383] = 1.0
        norm = math.sqrt(sum(v * v for v in vec))
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._encode(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._encode(text)


class FakeLLMProvider:
    """Deterministic LLM test double returning preconfigured JSON strings or raising."""

    def __init__(
        self,
        response_text: str | None = None,
        error: Exception | None = None,
        responses: list[str] | None = None,
    ) -> None:
        self.response_text = response_text
        self.error = error
        self.responses = list(responses) if responses is not None else None
        self.calls: list[tuple[str, str]] = []

    def generate_json(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append((system_prompt, user_prompt))
        if self.error is not None:
            raise self.error
        if self.responses is not None:
            if not self.responses:
                raise AssertionError("FakeLLMProvider ran out of queued responses.")
            return self.responses.pop(0)
        assert self.response_text is not None
        return self.response_text


def _policy_allow_and_route_llm() -> FakeLLMProvider:
    return FakeLLMProvider(
        responses=[
            json.dumps({"allowed": True, "category": "safe"}),
            json.dumps({"route": "policy_rag"}),
        ]
    )


def _write_sample_kb(kb_dir: Path) -> None:
    kb_dir.mkdir(parents=True, exist_ok=True)
    (kb_dir / "leave_policy.md").write_text(
        "# Annual and Sick Leave Policy\n\n"
        "- **Policy ID**: POL-HR-001\n\n"
        "## Annual Leave Entitlement\n\n"
        "Full-time employees receive 18 annual leave days per calendar year.\n\n"
        "## Sick Leave Entitlement\n\n"
        "Employees receive up to 10 paid sick leave days per calendar year.\n",
        encoding="utf-8",
    )
    (kb_dir / "vpn_policy.md").write_text(
        "# VPN and Remote Access Policy\n\n"
        "- **Policy ID**: POL-IT-002\n\n"
        "## Common Connection Drops\n\n"
        "Disconnect and reconnect ResolveVPN, then flush the local DNS cache.\n",
        encoding="utf-8",
    )


def test_parse_markdown_policy_heading_aware_chunking(tmp_path: Path) -> None:
    """Markdown parser extracts policy ID, title, sections, and bounded overlapping chunks."""
    kb_dir = tmp_path / "knowledge_base"
    kb_dir.mkdir()
    long_body = " ".join([f"word{i}" for i in range(250)])
    policy_file = kb_dir / "sample.md"
    policy_file.write_text(
        f"# Sample Policy\n\n- **Policy ID**: POL-TEST-01\n\n## Long Section\n\n{long_body}\n",
        encoding="utf-8",
    )

    parsed = parse_markdown_policy(policy_file, kb_dir, max_chunk_chars=300, overlap_chars=50)
    assert parsed.policy_id == "POL-TEST-01"
    assert parsed.title == "Sample Policy"
    assert parsed.source_path == "knowledge_base/sample.md"
    assert len(parsed.chunks) >= 2
    assert parsed.chunks[0].chunk_id == "POL-TEST-01:long-section:0"
    assert parsed.chunks[1].chunk_id == "POL-TEST-01:long-section:1"
    assert all(c.section == "Long Section" for c in parsed.chunks)


def test_idempotent_ingestion_and_document_updates(db_session: Session, tmp_path: Path) -> None:
    """Rerunning ingestion is idempotent and updates/deletes modified or removed files."""
    kb_dir = tmp_path / "knowledge_base"
    _write_sample_kb(kb_dir)
    embedder = DeterministicFakeEmbeddingProvider()

    first = ingest_knowledge_base(db_session, kb_dir, embedder)
    assert first.documents_scanned == 2
    assert first.documents_inserted == 2
    assert first.chunks_written == 3

    second = ingest_knowledge_base(db_session, kb_dir, embedder)
    assert second.documents_unchanged == 2
    assert second.documents_inserted == 0
    assert second.chunks_written == 0
    assert db_session.scalar(select(func.count(PolicyChunk.id))) == 3

    # Update one document and remove the other
    (kb_dir / "leave_policy.md").write_text(
        "# Annual and Sick Leave Policy\n\n"
        "- **Policy ID**: POL-HR-001\n\n"
        "## Annual Leave Entitlement\n\n"
        "Full-time employees receive 20 annual leave days per calendar year.\n",
        encoding="utf-8",
    )
    (kb_dir / "vpn_policy.md").unlink()

    third = ingest_knowledge_base(db_session, kb_dir, embedder)
    assert third.documents_updated == 1
    assert third.documents_deleted == 1
    assert third.chunks_written == 1
    assert db_session.scalar(select(func.count(PolicyDocument.id))) == 1
    assert db_session.scalar(select(func.count(PolicyChunk.id))) == 1


def test_pgvector_storage_and_semantic_retrieval(db_session: Session, tmp_path: Path) -> None:
    """PostgreSQL stores 384-dim vectors and retrieves the most relevant chunks."""
    kb_dir = tmp_path / "knowledge_base"
    _write_sample_kb(kb_dir)
    embedder = DeterministicFakeEmbeddingProvider()
    ingest_knowledge_base(db_session, kb_dir, embedder)

    stored_chunk = db_session.scalar(select(PolicyChunk).limit(1))
    assert stored_chunk is not None
    assert len(stored_chunk.embedding) == 384

    results = retrieve_relevant_chunks(
        db=db_session,
        query="How many annual leave days do employees get?",
        embedding_provider=embedder,
        top_k=2,
        relevance_threshold=0.5,
    )
    assert len(results) >= 1
    assert results[0].policy_id == "POL-HR-001"
    assert results[0].similarity_score >= 0.5

    empty_results = retrieve_relevant_chunks(
        db=db_session,
        query="What is the cafeteria lunch menu?",
        embedding_provider=embedder,
        top_k=3,
        relevance_threshold=0.8,
    )
    assert empty_results == []


def test_rag_grounded_answer_and_server_side_citations(
    client: TestClient, db_session: Session, tmp_path: Path
) -> None:
    """POST /api/v1/assistant/ask returns grounded answer and server-built citations."""
    kb_dir = tmp_path / "knowledge_base"
    _write_sample_kb(kb_dir)
    embedder = DeterministicFakeEmbeddingProvider()
    ingest_knowledge_base(db_session, kb_dir, embedder)

    fake_llm = FakeLLMProvider(
        response_text=json.dumps(
            {
                "status": "answered",
                "answer": "Full-time employees receive 18 annual leave days per calendar year.",
                "cited_chunk_ids": ["POL-HR-001:annual-leave-entitlement:0"],
            }
        )
    )
    app.dependency_overrides[get_llm_provider] = _policy_allow_and_route_llm
    app.dependency_overrides[get_rag_service] = lambda: RAGService(
        embedding_provider=embedder,
        llm_provider=fake_llm,
        top_k=3,
        relevance_threshold=0.35,
    )

    response = client.post(
        "/api/v1/assistant/ask",
        json={"question": "How many annual leave days do employees receive?"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    assert "18 annual leave days" in body["answer"]
    assert body["citations"] == [
        {
            "document": "Annual and Sick Leave Policy",
            "section": "Annual Leave Entitlement",
            "source": "knowledge_base/leave_policy.md",
            "chunk_id": "POL-HR-001:annual-leave-entitlement:0",
        }
    ]


def test_rag_rejects_fabricated_citations(
    client: TestClient, db_session: Session, tmp_path: Path
) -> None:
    """Fabricated chunk_ids are rejected and downgrade to insufficient_context."""
    kb_dir = tmp_path / "knowledge_base"
    _write_sample_kb(kb_dir)
    embedder = DeterministicFakeEmbeddingProvider()
    ingest_knowledge_base(db_session, kb_dir, embedder)

    fake_llm = FakeLLMProvider(
        response_text=json.dumps(
            {
                "status": "answered",
                "answer": "Employees receive 99 leave days.",
                "cited_chunk_ids": ["POL-FAKE:invented:0"],
            }
        )
    )
    app.dependency_overrides[get_llm_provider] = _policy_allow_and_route_llm
    app.dependency_overrides[get_rag_service] = lambda: RAGService(
        embedding_provider=embedder,
        llm_provider=fake_llm,
    )

    response = client.post(
        "/api/v1/assistant/ask",
        json={"question": "How many annual leave days do employees receive?"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "insufficient_context"
    assert body["citations"] == []


def test_rag_insufficient_context_on_empty_kb(client: TestClient) -> None:
    """Empty knowledge base returns insufficient_context without calling the LLM."""
    embedder = DeterministicFakeEmbeddingProvider()
    fake_llm = FakeLLMProvider(response_text="{}")
    app.dependency_overrides[get_llm_provider] = _policy_allow_and_route_llm
    app.dependency_overrides[get_rag_service] = lambda: RAGService(
        embedding_provider=embedder,
        llm_provider=fake_llm,
    )

    response = client.post(
        "/api/v1/assistant/ask",
        json={"question": "What is the stock option vesting schedule?"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "insufficient_context"
    assert body["citations"] == []
    assert fake_llm.calls == []


def test_assistant_rejects_blank_or_short_question(client: TestClient) -> None:
    """Blank or too-short questions are rejected with HTTP 422."""
    resp_blank = client.post("/api/v1/assistant/ask", json={"question": "   "})
    assert resp_blank.status_code == 422

    resp_short = client.post("/api/v1/assistant/ask", json={"question": "hi"})
    assert resp_short.status_code == 422


def test_assistant_missing_api_key_returns_503_and_preserves_tickets(
    client: TestClient, db_session: Session, tmp_path: Path
) -> None:
    """Missing GEMINI_API_KEY returns 503 for /assistant/ask without breaking /tickets."""
    kb_dir = tmp_path / "knowledge_base"
    _write_sample_kb(kb_dir)
    embedder = DeterministicFakeEmbeddingProvider()
    ingest_knowledge_base(db_session, kb_dir, embedder)

    unconfigured_llm = GeminiLLMProvider(api_key=None, model="gemini-2.5-flash")
    app.dependency_overrides[get_llm_provider] = lambda: unconfigured_llm
    app.dependency_overrides[get_rag_service] = lambda: RAGService(
        embedding_provider=embedder,
        llm_provider=unconfigured_llm,
    )

    ask_resp = client.post(
        "/api/v1/assistant/ask",
        json={"question": "How many annual leave days do employees receive?"},
    )
    assert ask_resp.status_code == 503
    assert "GEMINI_API_KEY" in ask_resp.json()["detail"]

    health_resp = client.get("/health")
    assert health_resp.status_code == 200

    ticket_resp = client.post(
        "/api/v1/tickets",
        json={"title": "Laptop issue", "description": "Screen flickers after sleep."},
    )
    assert ticket_resp.status_code == 201


def test_assistant_malformed_llm_response_returns_502(
    client: TestClient, db_session: Session, tmp_path: Path
) -> None:
    """Malformed JSON or provider errors return HTTP 502 with a safe message."""
    kb_dir = tmp_path / "knowledge_base"
    _write_sample_kb(kb_dir)
    embedder = DeterministicFakeEmbeddingProvider()
    ingest_knowledge_base(db_session, kb_dir, embedder)

    app.dependency_overrides[get_llm_provider] = _policy_allow_and_route_llm
    app.dependency_overrides[get_rag_service] = lambda: RAGService(
        embedding_provider=embedder,
        llm_provider=FakeLLMProvider(response_text="not valid json"),
    )
    bad_json_resp = client.post(
        "/api/v1/assistant/ask",
        json={"question": "How many annual leave days do employees receive?"},
    )
    assert bad_json_resp.status_code == 502

    app.dependency_overrides[get_rag_service] = lambda: RAGService(
        embedding_provider=embedder,
        llm_provider=FakeLLMProvider(error=LLMProviderError("Upstream timeout")),
    )
    err_resp = client.post(
        "/api/v1/assistant/ask",
        json={"question": "How many annual leave days do employees receive?"},
    )
    assert err_resp.status_code == 502


@pytest.mark.slow
def test_real_sentence_transformer_embedding_and_retrieval(
    db_session: Session, tmp_path: Path
) -> None:
    """Verify real all-MiniLM-L6-v2 384-dim embeddings and pgvector semantic ranking."""
    kb_dir = tmp_path / "knowledge_base"
    _write_sample_kb(kb_dir)
    provider = get_embedding_provider()

    ingest_knowledge_base(db_session, kb_dir, provider)
    results = retrieve_relevant_chunks(
        db=db_session,
        query="How many paid vacation days do full-time staff get each year?",
        embedding_provider=provider,
        top_k=2,
        relevance_threshold=0.25,
    )
    assert len(results) >= 1
    assert results[0].policy_id == "POL-HR-001"


@pytest.mark.slow
def test_real_sentence_transformer_typo_retrieval_regression(
    client: TestClient, db_session: Session, tmp_path: Path
) -> None:
    """Regression: minor typo ('employes') still retrieves leave policy above threshold."""
    kb_dir = tmp_path / "knowledge_base"
    _write_sample_kb(kb_dir)
    provider = get_embedding_provider()
    ingest_knowledge_base(db_session, kb_dir, provider)

    results = retrieve_relevant_chunks(
        db=db_session,
        query="How many annual leave days do employes receive?",
        embedding_provider=provider,
        top_k=3,
        relevance_threshold=0.35,
    )
    assert len(results) >= 1
    assert results[0].chunk_id == "POL-HR-001:annual-leave-entitlement:0"
    assert results[0].similarity_score >= 0.35

    fake_llm = FakeLLMProvider(
        response_text=json.dumps(
            {
                "status": "answered",
                "answer": "Full-time employees receive 18 annual leave days per calendar year.",
                "cited_chunk_ids": ["POL-HR-001:annual-leave-entitlement:0"],
            }
        )
    )
    app.dependency_overrides[get_llm_provider] = _policy_allow_and_route_llm
    app.dependency_overrides[get_rag_service] = lambda: RAGService(
        embedding_provider=provider,
        llm_provider=fake_llm,
    )
    response = client.post(
        "/api/v1/assistant/ask",
        json={"question": "How many annual leave days do employes receive?"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    assert body["citations"][0]["chunk_id"] == "POL-HR-001:annual-leave-entitlement:0"
