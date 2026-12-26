"""Deterministic tests for embedding pre-warming, Gemini client reuse, and bounded retries."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.v1.assistant import get_mcp_client_factory
from app.main import app
from app.security.input_guardrail import InputGuardrail
from app.services.embedding_service import SentenceTransformerEmbeddingProvider
from app.services.llm_service import (
    GeminiLLMProvider,
    LLMConfigurationError,
    LLMProviderError,
    LLMServiceUnavailableError,
)


class _FakeAPIError(Exception):
    def __init__(self, code: int, retry_after: str | None = None) -> None:
        super().__init__(f"API error {code}")
        self.code = code
        headers = {"Retry-After": retry_after} if retry_after is not None else {}
        self.response = SimpleNamespace(headers=headers)


def test_embedding_provider_initialization_and_reuse(monkeypatch: pytest.MonkeyPatch) -> None:
    """warmup() initializes the model once and subsequent calls reuse it."""
    provider = SentenceTransformerEmbeddingProvider(model_name="fake-model", dimension=3)
    fake_model = MagicMock()
    fake_model.encode.return_value = MagicMock(tolist=lambda: [0.1, 0.2, 0.3])
    fake_model.encode.return_value = [MagicMock(tolist=lambda: [0.1, 0.2, 0.3])]

    load_calls = 0

    def _fake_get_model():
        nonlocal load_calls
        load_calls += 1
        provider._model = fake_model
        return fake_model

    monkeypatch.setattr(provider, "_get_model", _fake_get_model)
    assert provider.is_ready is False
    elapsed_ms = provider.warmup()
    assert elapsed_ms >= 0.0

    # Simulate real _get_model caching behavior
    provider._model = fake_model
    monkeypatch.undo()
    vec = provider.embed_query("hello")
    assert vec == [0.1, 0.2, 0.3]
    assert provider.is_ready is True
    assert load_calls == 1


def test_readiness_reflects_prewarm_failure(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When PREWARM_EMBEDDINGS=true and pre-warming failed, /ready returns HTTP 503."""
    from app.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "prewarm_embeddings", True)
    app.state.embedding_prewarm_failed = True
    try:
        resp = client.get("/ready")
        assert resp.status_code == 503
        assert "Embedding model" in resp.json()["detail"]
    finally:
        app.state.embedding_prewarm_failed = False


def test_gemini_client_reuse_and_shutdown_cleanup() -> None:
    """GeminiLLMProvider reuses one client across calls and closes it on shutdown."""
    sleeps: list[float] = []
    provider = GeminiLLMProvider(
        api_key="dummy-key",
        model="gemini-3.5-flash-lite",
        sleep_fn=sleeps.append,
    )
    fake_client = MagicMock()
    fake_client.models.generate_content.return_value = SimpleNamespace(text='{"ok": true}')
    provider._client = fake_client

    assert provider.generate_json("sys", "user1") == '{"ok": true}'
    assert provider.generate_json("sys", "user2") == '{"ok": true}'
    assert fake_client.models.generate_content.call_count == 2

    provider.close()
    fake_client.close.assert_called_once()
    assert provider._client is None


def test_transient_error_recovery_respects_retry_after() -> None:
    """429 with Retry-After and 503 recover within max_retries=2."""
    sleeps: list[float] = []
    provider = GeminiLLMProvider(
        api_key="dummy-key",
        model="gemini-3.5-flash-lite",
        max_retries=2,
        request_deadline_seconds=30.0,
        sleep_fn=sleeps.append,
    )
    fake_client = MagicMock()
    fake_client.models.generate_content.side_effect = [
        _FakeAPIError(429, retry_after="1.5"),
        _FakeAPIError(503),
        SimpleNamespace(text='{"recovered": true}'),
    ]
    provider._client = fake_client

    out = provider.generate_json("sys", "user")
    assert out == '{"recovered": true}'
    assert fake_client.models.generate_content.call_count == 3
    assert len(sleeps) == 2
    assert sleeps[0] == 1.5


def test_retry_exhaustion_raises_service_unavailable() -> None:
    """Exhausting max_retries=2 on 503 raises LLMServiceUnavailableError."""
    sleeps: list[float] = []
    provider = GeminiLLMProvider(
        api_key="dummy-key",
        model="gemini-3.5-flash-lite",
        max_retries=2,
        request_deadline_seconds=30.0,
        sleep_fn=sleeps.append,
    )
    fake_client = MagicMock()
    fake_client.models.generate_content.side_effect = _FakeAPIError(503)
    provider._client = fake_client

    with pytest.raises(LLMServiceUnavailableError):
        provider.generate_json("sys", "user")

    assert fake_client.models.generate_content.call_count == 3
    assert len(sleeps) == 2


def test_permanent_errors_are_not_retried() -> None:
    """400/404 and 401/403 fail immediately without retries."""
    sleeps: list[float] = []
    provider = GeminiLLMProvider(
        api_key="dummy-key",
        model="gemini-3.5-flash-lite",
        max_retries=2,
        sleep_fn=sleeps.append,
    )
    fake_client = MagicMock()
    fake_client.models.generate_content.side_effect = _FakeAPIError(400)
    provider._client = fake_client

    with pytest.raises(LLMProviderError):
        provider.generate_json("sys", "user")
    assert fake_client.models.generate_content.call_count == 1
    assert sleeps == []

    fake_client.models.generate_content.reset_mock()
    fake_client.models.generate_content.side_effect = _FakeAPIError(401)
    with pytest.raises(LLMConfigurationError):
        provider.generate_json("sys", "user")
    assert fake_client.models.generate_content.call_count == 1
    assert sleeps == []


def test_request_deadline_stops_retries() -> None:
    """Retries stop immediately when the monotonic request deadline is reached."""
    now = 100.0

    def _monotonic() -> float:
        return now

    def _sleep(sec: float) -> None:
        nonlocal now
        now += sec

    provider = GeminiLLMProvider(
        api_key="dummy-key",
        model="gemini-3.5-flash-lite",
        max_retries=2,
        request_deadline_seconds=1.0,
        sleep_fn=_sleep,
        monotonic_fn=_monotonic,
    )
    fake_client = MagicMock()

    def _slow_503(*args, **kwargs):
        nonlocal now
        now += 0.95
        raise _FakeAPIError(503)

    fake_client.models.generate_content.side_effect = _slow_503
    provider._client = fake_client

    with pytest.raises(LLMServiceUnavailableError):
        provider.generate_json("sys", "user")

    assert fake_client.models.generate_content.call_count == 1


def test_security_classifier_fails_closed_after_retry_exhaustion(
    client: TestClient,
) -> None:
    """When classifier retries are exhausted on 503, request is blocked without tool calls."""
    sleeps: list[float] = []
    provider = GeminiLLMProvider(
        api_key="dummy-key",
        model="gemini-3.5-flash-lite",
        max_retries=2,
        sleep_fn=sleeps.append,
    )
    fake_client = MagicMock()
    fake_client.models.generate_content.side_effect = _FakeAPIError(503)
    provider._client = fake_client

    guardrail = InputGuardrail(llm_provider=provider)
    decision = guardrail.evaluate("How many annual leave days do employees receive?")
    assert decision.allowed is False
    assert decision.category == "classifier_unavailable"
    assert fake_client.models.generate_content.call_count == 3

    from app.services.llm_service import get_llm_provider

    mcp_called = False

    def _fail_mcp():
        nonlocal mcp_called
        mcp_called = True
        raise AssertionError("MCP must not execute when security classifier is unavailable")

    app.dependency_overrides[get_llm_provider] = lambda: provider
    app.dependency_overrides[get_mcp_client_factory] = lambda: _fail_mcp
    resp = client.post(
        "/api/v1/assistant/ask",
        json={"question": "How many annual leave days do E102 have remaining?"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "blocked"
    assert resp.json()["tools_used"] == []
    assert mcp_called is False
