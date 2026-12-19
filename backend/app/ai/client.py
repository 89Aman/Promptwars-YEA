"""Async AI client abstraction for Google Cloud Vertex AI Gemini 3.5."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

from app.config import Settings
from app.models.analysis import RawInsightDraft

T = TypeVar("T", bound=BaseModel)

_TRANSIENT_MARKERS = (
    "429",
    "500",
    "502",
    "503",
    "504",
    "resource_exhausted",
    "unavailable",
    "deadline",
    "timeout",
    "temporarily",
    "connection reset",
)


class SynthesisDraftBundle(BaseModel):
    """Structured output bundle returned by the synthesis model."""

    drafts: list[RawInsightDraft]
    coverage_summary: str


class AIClient(Protocol):
    """Protocol implemented by VertexGeminiClient."""

    async def generate_structured_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        model_id: str,
    ) -> T:
        """Generate structured JSON validated against the supplied Pydantic schema."""
        ...

    async def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        model_id: str,
    ) -> str:
        """Generate a complete Markdown/text response."""
        ...

    def stream_text(
        self,
        system_prompt: str,
        user_prompt: str,
        model_id: str,
    ) -> AsyncIterator[str]:
        """Yield incremental text chunks from the model."""
        ...


def _is_transient_error(exc: Exception) -> bool:
    message = f"{type(exc).__name__}: {exc}".lower()
    return any(marker in message for marker in _TRANSIENT_MARKERS)


class VertexGeminiClient:
    """Google Cloud Vertex AI Model Garden client using the official google-genai SDK."""

    def __init__(
        self,
        settings: Settings,
        max_attempts: int = 3,
        base_backoff_seconds: float = 0.5,
        request_timeout_seconds: float = 60.0,
    ) -> None:
        self._settings = settings
        self._max_attempts = max(1, max_attempts)
        self._base_backoff_seconds = base_backoff_seconds
        self._request_timeout_seconds = max(0.1, request_timeout_seconds)
        self._client: Any | None = None

    def _get_client(self) -> Any:
        if self._client is None:
            from google import genai

            self._client = genai.Client(
                vertexai=self._settings.google_genai_use_vertexai,
                project=self._settings.google_cloud_project,
                location=self._settings.google_cloud_location,
            )
        return self._client

    async def generate_structured_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        model_id: str,
    ) -> T:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            response_mime_type="application/json",
            response_schema=schema,
            temperature=0.2,
            max_output_tokens=4096,
            thinking_config=types.ThinkingConfig(
                thinking_level=types.ThinkingLevel.LOW,
            ),
        )
        client = self._get_client()

        last_exc: Exception | None = None
        for attempt in range(self._max_attempts):
            try:
                response = await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=model_id,
                        contents=user_prompt,
                        config=config,
                    ),
                    timeout=self._request_timeout_seconds,
                )
                parsed = getattr(response, "parsed", None)
                if isinstance(parsed, schema):
                    return parsed
                text = getattr(response, "text", None) or ""
                if not text.strip():
                    raise ValueError(f"Empty structured response from model {model_id}.")
                return schema.model_validate_json(text)
            except Exception as exc:
                last_exc = exc
                if attempt + 1 >= self._max_attempts or not _is_transient_error(exc):
                    raise
                await asyncio.sleep(self._base_backoff_seconds * (2**attempt))

        assert last_exc is not None
        raise last_exc

    async def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        model_id: str,
    ) -> str:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.4,
            max_output_tokens=4096,
        )
        client = self._get_client()

        last_exc: Exception | None = None
        for attempt in range(self._max_attempts):
            try:
                response = await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=model_id,
                        contents=user_prompt,
                        config=config,
                    ),
                    timeout=self._request_timeout_seconds,
                )
                return str(getattr(response, "text", "") or "")
            except Exception as exc:
                last_exc = exc
                if attempt + 1 >= self._max_attempts or not _is_transient_error(exc):
                    raise
                await asyncio.sleep(self._base_backoff_seconds * (2**attempt))

        assert last_exc is not None
        raise last_exc

    async def stream_text(
        self,
        system_prompt: str,
        user_prompt: str,
        model_id: str,
    ) -> AsyncIterator[str]:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.3,
            max_output_tokens=1536,
        )
        client = self._get_client()

        last_exc: Exception | None = None
        for attempt in range(self._max_attempts):
            try:
                stream = await client.aio.models.generate_content_stream(
                    model=model_id,
                    contents=user_prompt,
                    config=config,
                )
                async for chunk in stream:
                    text = getattr(chunk, "text", None)
                    if text:
                        yield str(text)
                return
            except Exception as exc:
                last_exc = exc
                if attempt + 1 >= self._max_attempts or not _is_transient_error(exc):
                    raise
                await asyncio.sleep(self._base_backoff_seconds * (2**attempt))

        if last_exc is not None:
            raise last_exc


def build_ai_client(settings: Settings) -> AIClient:
    """Create the Vertex AI Gemini 3.5 client from runtime settings."""
    return VertexGeminiClient(settings=settings)
