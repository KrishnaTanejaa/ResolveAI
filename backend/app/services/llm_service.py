"""Minimal LLM provider abstraction and resilient Google Gen AI (Gemini) client."""

import contextvars
import logging
import random
import threading
import time
from collections.abc import Callable
from functools import lru_cache
from typing import Any, Protocol

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_TRANSIENT_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
_llm_metrics_var: contextvars.ContextVar[dict[str, int] | None] = contextvars.ContextVar(
    "resolveai_llm_metrics",
    default=None,
)


class LLMConfigurationError(Exception):
    """Raised when AI functionality is requested without valid LLM configuration."""


class LLMProviderError(Exception):
    """Raised when the upstream LLM provider fails permanently or returns invalid output."""


class LLMServiceUnavailableError(LLMProviderError):
    """Raised when transient upstream LLM errors persist after bounded retries."""


class LLMProvider(Protocol):
    """Protocol for structured JSON text generation."""

    def generate_json(self, system_prompt: str, user_prompt: str) -> str:
        """Generate a JSON-formatted response string from system and user prompts."""
        ...


def reset_llm_request_metrics() -> contextvars.Token[dict[str, int] | None]:
    """Initialize per-request LLM call and retry counters."""
    return _llm_metrics_var.set({"llm_calls": 0, "llm_retries": 0})


def get_llm_request_metrics() -> dict[str, int]:
    """Return current per-request LLM call and retry counters."""
    metrics = _llm_metrics_var.get()
    return dict(metrics) if metrics is not None else {"llm_calls": 0, "llm_retries": 0}


def _record_llm_metric(key: str) -> None:
    metrics = _llm_metrics_var.get()
    if metrics is not None:
        metrics[key] = metrics.get(key, 0) + 1


def _extract_status_code(exc: Exception) -> int | None:
    for attr in ("code", "status_code"):
        val = getattr(exc, attr, None)
        if isinstance(val, int):
            return val
    return None


def _extract_retry_after_seconds(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if not headers or not hasattr(headers, "get"):
        return None
    raw = headers.get("Retry-After") or headers.get("retry-after")
    if not raw:
        return None
    try:
        parsed = float(str(raw).strip())
        return parsed if parsed > 0 else None
    except ValueError:
        return None


def _classify_transient_error(exc: Exception) -> str | None:
    if isinstance(exc, TimeoutError):
        return "timeout"
    status_code = _extract_status_code(exc)
    if status_code == 429:
        return "rate_limit_429"
    if status_code == 503:
        return "service_unavailable_503"
    if status_code in _TRANSIENT_STATUS_CODES:
        return f"upstream_{status_code}"
    if isinstance(exc, OSError):
        return "network_error"
    return None


class GeminiLLMProvider:
    """Thread-safe reusable Google Gen AI SDK provider with bounded retries."""

    def __init__(
        self,
        api_key: str | None,
        model: str,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
        request_deadline_seconds: float = 45.0,
        sleep_fn: Callable[[float], None] = time.sleep,
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._api_key = api_key.strip() if api_key else ""
        self.model = model.strip()
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(0, max_retries)
        self.request_deadline_seconds = max(1.0, request_deadline_seconds)
        self._sleep_fn = sleep_fn
        self._monotonic_fn = monotonic_fn
        self._client: Any = None
        self._client_lock = threading.Lock()

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        with self._client_lock:
            if self._client is not None:
                return self._client
            try:
                from google import genai
                from google.genai import types
            except ImportError as exc:
                raise LLMConfigurationError("Google Gen AI SDK is not installed.") from exc

            timeout_ms = max(1000, int(self.timeout_seconds * 1000))
            # Disable SDK-level retries so our deadline-bounded retry loop is the single layer.
            http_options = types.HttpOptions(
                timeout=timeout_ms,
                retry_options=types.HttpRetryOptions(attempts=1),
            )
            self._client = genai.Client(api_key=self._api_key, http_options=http_options)
            return self._client

    def close(self) -> None:
        """Close the reusable Gemini client during application shutdown."""
        with self._client_lock:
            if self._client is not None:
                close_fn = getattr(self._client, "close", None)
                if callable(close_fn):
                    try:
                        close_fn()
                    except Exception as exc:
                        logger.warning("Error closing Gemini client (%s)", type(exc).__name__)
                self._client = None

    def generate_json(self, system_prompt: str, user_prompt: str) -> str:
        """Call Gemini models.generate_content with client reuse and bounded retries."""
        if not self._api_key:
            raise LLMConfigurationError(
                "AI assistant is not configured. Set GEMINI_API_KEY in the environment."
            )
        if not self.model:
            raise LLMConfigurationError(
                "AI assistant model is not configured. Set GEMINI_MODEL in the environment."
            )

        from google.genai import types

        client = self._get_client()
        deadline = self._monotonic_fn() + self.request_deadline_seconds
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.0,
            response_mime_type="application/json",
        )

        last_transient_category: str | None = None
        for attempt in range(self.max_retries + 1):
            if self._monotonic_fn() >= deadline:
                raise LLMServiceUnavailableError(
                    "The AI service request deadline was exceeded. Please try again shortly."
                )

            _record_llm_metric("llm_calls")
            try:
                response = client.models.generate_content(
                    model=self.model,
                    contents=user_prompt,
                    config=config,
                )
                text = getattr(response, "text", None)
                if not text or not text.strip():
                    raise LLMProviderError("The AI provider returned an empty response.")
                return text.strip()
            except LLMConfigurationError:
                raise
            except LLMProviderError:
                raise
            except Exception as exc:
                status_code = _extract_status_code(exc)
                if status_code in (401, 403):
                    logger.warning("Gemini authentication/authorization error (%s)", status_code)
                    raise LLMConfigurationError(
                        "AI provider authentication failed. Verify GEMINI_API_KEY."
                    ) from exc

                category = _classify_transient_error(exc)
                if category is None:
                    logger.warning(
                        "Gemini permanent provider failure (%s status=%s)",
                        type(exc).__name__,
                        status_code,
                    )
                    raise LLMProviderError(
                        "The AI provider could not complete the request."
                    ) from exc

                last_transient_category = category
                if attempt >= self.max_retries:
                    break

                remaining = deadline - self._monotonic_fn()
                if remaining <= 0.1:
                    break

                retry_after = _extract_retry_after_seconds(exc)
                if retry_after is not None:
                    delay = min(retry_after, max(0.0, remaining - 0.05))
                else:
                    base_backoff = 0.5 * (2**attempt)
                    jitter = random.uniform(0.0, 0.25)
                    delay = min(base_backoff + jitter, 5.0, max(0.0, remaining - 0.05))

                if delay <= 0.0:
                    break

                _record_llm_metric("llm_retries")
                logger.warning(
                    "Transient Gemini error category=%s attempt=%d/%d retrying_in=%.2fs",
                    category,
                    attempt + 1,
                    self.max_retries + 1,
                    delay,
                )
                self._sleep_fn(delay)

        logger.warning(
            "Gemini retries exhausted category=%s retries=%d",
            last_transient_category,
            self.max_retries,
        )
        raise LLMServiceUnavailableError(
            "The AI service is temporarily unavailable due to high demand. "
            "Please try again shortly."
        )


@lru_cache
def get_llm_provider() -> GeminiLLMProvider:
    """Return a cached singleton GeminiLLMProvider from current application settings."""
    settings = get_settings()
    return GeminiLLMProvider(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        timeout_seconds=settings.gemini_timeout_seconds,
        max_retries=settings.llm_max_retries,
        request_deadline_seconds=settings.llm_request_deadline_seconds,
    )
