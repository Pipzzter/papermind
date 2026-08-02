"""
Gemini provider
===============

:class:`BaseLLMClient` implemented over Google's ``google-genai`` SDK. The model
is configurable via ``GEMINI_MODEL`` (see ``app.core.config``).

The SDK is synchronous, so every network call is pumped across
``asyncio.to_thread`` — including the streaming iterator, which needs the
``_STREAM_DONE`` sentinel because ``StopIteration`` cannot cross a thread
boundary.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, AsyncIterator, ClassVar, Optional, Type

from google import genai
from google.genai import types
from pydantic import BaseModel

from app.core.config import get_settings
from app.services.agents.providers.base import (
    AIProvider,
    BaseLLMClient,
    Content,
    ImagePart,
    LLMResponse,
    T,
    TextPart,
    as_parts,
    call_with_retry,
)

logger = logging.getLogger(__name__)

# Sentinel used to signal exhaustion when pumping a blocking iterator across
# ``asyncio.to_thread`` (``StopIteration`` cannot cross a thread boundary).
_STREAM_DONE = object()


def _next_or_done(iterator) -> object:
    """Return ``next(iterator)`` or the ``_STREAM_DONE`` sentinel at exhaustion."""
    try:
        return next(iterator)
    except StopIteration:
        return _STREAM_DONE


class GeminiClient(BaseLLMClient):
    """Google Gemini via the official ``google-genai`` SDK.

    Usage:
        client = GeminiClient(api_key=key)
        response = await client.generate("Your prompt here")
        structured = await client.generate_structured("Your prompt", MySchema)
    """

    provider: ClassVar[AIProvider] = AIProvider.GEMINI

    def __init__(
        self,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
    ) -> None:
        settings = get_settings()
        self.model = model or settings.gemini_model
        self.client = genai.Client(api_key=api_key or settings.gemini_api_key)

    # -- helpers ------------------------------------------------------------- #
    @staticmethod
    def _to_sdk_contents(contents: Content) -> Any:
        """Translate neutral parts into ``google.genai`` ``Part`` objects."""
        if isinstance(contents, str):
            return contents
        sdk_parts = []
        for part in as_parts(contents):
            if isinstance(part, ImagePart):
                sdk_parts.append(
                    types.Part.from_bytes(data=part.data, mime_type=part.mime_type)
                )
            elif isinstance(part, TextPart):
                sdk_parts.append(types.Part.from_text(text=part.text))
            else:  # pragma: no cover - guarded by the ContentPart union
                raise TypeError(f"Unsupported content part: {type(part)!r}")
        return sdk_parts

    @staticmethod
    def _config(
        max_tokens: int, schema: Optional[Type[BaseModel]] = None
    ) -> types.GenerateContentConfig:
        """Build a request config, adding JSON-schema constraints when asked."""
        if schema is None:
            return types.GenerateContentConfig(max_output_tokens=max_tokens)
        return types.GenerateContentConfig(
            max_output_tokens=max_tokens,
            response_mime_type="application/json",
            response_json_schema=schema.model_json_schema(),
        )

    async def _generate(
        self,
        contents: Any,
        config: types.GenerateContentConfig,
        max_retries: int,
    ) -> LLMResponse:
        """One ``generate_content`` call with shared backoff, mapped to the DTO."""

        async def _once() -> LLMResponse:
            response = await asyncio.to_thread(
                self.client.models.generate_content,
                model=self.model,
                contents=contents,
                config=config,
            )
            usage = response.usage_metadata
            prompt_tokens = getattr(usage, "prompt_token_count", None)
            completion_tokens = getattr(usage, "candidates_token_count", None)
            cached_tokens = getattr(usage, "cached_content_token_count", None)

            logger.info(
                "Gemini response received: model=%s, prompt_tokens=%s, "
                "completion_tokens=%s, cached=%s",
                self.model,
                prompt_tokens,
                completion_tokens,
                cached_tokens,
            )
            return LLMResponse(
                text=response.text or "",
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                cached_tokens=cached_tokens,
            )

        return await call_with_retry(
            _once, max_retries=max_retries, what=f"Gemini {self.model}"
        )

    # -- text ---------------------------------------------------------------- #
    async def generate(
        self,
        prompt: str,
        max_tokens: int = 65536,
        max_retries: int = 3,
    ) -> LLMResponse:
        logger.debug("Sending request to Gemini API: model=%s", self.model)
        return await self._generate(prompt, self._config(max_tokens), max_retries)

    async def generate_stream(
        self,
        prompt: str,
        max_tokens: int = 65536,
    ) -> AsyncIterator[str]:
        async for chunk in self.generate_content_stream(
            prompt, max_tokens=max_tokens
        ):
            yield chunk

    # -- structured ---------------------------------------------------------- #
    async def generate_structured(
        self,
        prompt: str,
        schema: Type[T],
        max_tokens: int = 65536,
        max_retries: int = 3,
    ) -> T:
        logger.debug(
            "Sending structured request to Gemini API: model=%s, schema=%s",
            self.model,
            schema.__name__,
        )
        response = await self._generate(
            prompt, self._config(max_tokens, schema), max_retries
        )

        if not response.text:
            raise ValueError(
                f"Gemini returned empty response for schema {schema.__name__}. "
                "This can happen when thinking mode conflicts with structured output."
            )

        logger.debug(
            "Parsing structured response for schema=%s, text_length=%d, preview=%s",
            schema.__name__,
            len(response.text),
            response.text[:200],
        )
        return schema.model_validate_json(response.text)

    # -- multimodal ---------------------------------------------------------- #
    async def generate_content(
        self,
        contents: Content,
        *,
        max_tokens: int = 8192,
        schema: Optional[Type[BaseModel]] = None,
        max_retries: int = 3,
    ) -> LLMResponse:
        return await self._generate(
            self._to_sdk_contents(contents),
            self._config(max_tokens, schema),
            max_retries,
        )

    async def generate_content_stream(
        self,
        contents: Content,
        *,
        max_tokens: int = 8192,
    ) -> AsyncIterator[str]:
        """Stream deltas for text or multimodal ``contents``.

        Wraps the SDK's synchronous ``generate_content_stream`` iterator and
        pumps it across ``asyncio.to_thread`` so the blocking network reads never
        stall the event loop.
        """
        logger.debug("Opening Gemini stream: model=%s", self.model)
        sdk_contents = self._to_sdk_contents(contents)
        config = self._config(max_tokens)

        def _open_stream():
            return self.client.models.generate_content_stream(
                model=self.model,
                contents=sdk_contents,
                config=config,
            )

        stream = await asyncio.to_thread(_open_stream)
        iterator = iter(stream)

        while True:
            chunk = await asyncio.to_thread(_next_or_done, iterator)
            if chunk is _STREAM_DONE:
                break
            text = getattr(chunk, "text", None)
            if text:
                yield text


def validate_gemini_key(api_key: str, timeout_ms: int = 5000) -> None:
    """Make one cheap Gemini call to verify ``api_key`` works; raise on failure.

    Blocking — call via ``asyncio.to_thread``. ``list`` returns a lazy pager, so
    we force at least one page to make an invalid key raise here rather than on
    first real use.
    """
    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=timeout_ms),
    )
    next(iter(client.models.list()), None)
