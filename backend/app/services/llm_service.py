"""Minimal LLM provider abstraction and Google Gen AI (Gemini) implementation."""

import logging
from typing import Protocol

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class LLMConfigurationError(Exception):
    """Raised when AI functionality is requested without valid LLM configuration."""


class LLMProviderError(Exception):
    """Raised when the upstream LLM provider fails, times out, or returns invalid output."""


class LLMProvider(Protocol):
    """Protocol for structured JSON text generation."""

    def generate_json(self, system_prompt: str, user_prompt: str) -> str:
        """Generate a JSON-formatted response string from system and user prompts."""
        ...


class GeminiLLMProvider:
    """Google Gen AI SDK implementation of LLMProvider."""

    def __init__(self, api_key: str | None, model: str, timeout_seconds: float = 30.0) -> None:
        self._api_key = api_key.strip() if api_key else ""
        self.model = model.strip()
        self.timeout_seconds = timeout_seconds

    def generate_json(self, system_prompt: str, user_prompt: str) -> str:
        """Call Gemini models.generate_content with bounded timeout and JSON output."""
        if not self._api_key:
            raise LLMConfigurationError(
                "AI assistant is not configured. Set GEMINI_API_KEY in the environment."
            )
        if not self.model:
            raise LLMConfigurationError(
                "AI assistant model is not configured. Set GEMINI_MODEL in the environment."
            )

        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise LLMConfigurationError("Google Gen AI SDK is not installed.") from exc

        timeout_ms = max(1000, int(self.timeout_seconds * 1000))
        try:
            client = genai.Client(
                api_key=self._api_key,
                http_options=types.HttpOptions(timeout=timeout_ms),
            )
            response = client.models.generate_content(
                model=self.model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.0,
                    response_mime_type="application/json",
                ),
            )
        except LLMConfigurationError:
            raise
        except Exception as exc:
            logger.warning("Gemini provider request failed (%s)", type(exc).__name__)
            raise LLMProviderError(
                "The AI provider could not complete the request. Please try again later."
            ) from exc

        text = getattr(response, "text", None)
        if not text or not text.strip():
            raise LLMProviderError("The AI provider returned an empty response.")
        return text.strip()


def get_llm_provider() -> GeminiLLMProvider:
    """Construct a GeminiLLMProvider from current application settings."""
    settings = get_settings()
    return GeminiLLMProvider(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        timeout_seconds=settings.gemini_timeout_seconds,
    )
