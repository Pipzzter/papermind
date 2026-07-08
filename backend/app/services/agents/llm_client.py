"""
Gemini LLM Client
=================

Client for interacting with Google's Gemini API using the official google-genai SDK.
The Gemini model is configurable via the ``GEMINI_MODEL`` environment variable
(see ``app.core.config``); it defaults to the latest Gemini flash model.
"""

import asyncio
import logging
import random
from typing import Any, AsyncIterator, Optional, Type, TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

from app.core.config import get_settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# Sentinel used to signal exhaustion when pumping a blocking iterator across
# ``asyncio.to_thread`` (``StopIteration`` cannot cross a thread boundary).
_STREAM_DONE = object()


def _next_or_done(iterator) -> object:
    """Return ``next(iterator)`` or the ``_STREAM_DONE`` sentinel at exhaustion.

    ``StopIteration`` raised inside a worker thread cannot propagate out of
    ``asyncio.to_thread`` cleanly, so we translate it into a sentinel value.
    """
    try:
        return next(iterator)
    except StopIteration:
        return _STREAM_DONE


class GeminiResponse(BaseModel):
    """Response from Gemini API."""

    text: str
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    cached_tokens: Optional[int] = None


class GeminiClient:
    """
    Client for Google Gemini API using the official google-genai SDK.

    The model is configurable via the ``GEMINI_MODEL`` env var (defaults to the
    latest Gemini flash model). Features:
    - thinking_level parameter (low/medium/high)
    - Structured output via Pydantic models
    - Retry logic with exponential backoff for rate limits

    Usage:
        client = GeminiClient()
        response = await client.generate("Your prompt here")
        structured = await client.generate_structured("Your prompt", MySchema)
    """

    def __init__(
        self,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
    ) -> None:
        settings = get_settings()
        self.model = model or settings.gemini_model
        self.client = genai.Client(
            api_key=api_key or settings.gemini_api_key
        )

    async def generate(
        self,
        prompt: str,
        max_tokens: int = 65536,
        max_retries: int = 3,
    ) -> GeminiResponse:
        """
        Generate text using Gemini API.

        Args:
            prompt: The prompt to send to the model
            max_tokens: Maximum output tokens (default 64k)
            max_retries: Number of retries for transient errors

        Returns:
            GeminiResponse with generated text and token usage
        """
        config = types.GenerateContentConfig(
            max_output_tokens=max_tokens,
        )

        logger.debug(
            "Sending request to Gemini API: model=%s",
            self.model,
        )

        return await self._call_with_retry(prompt, config, max_retries)

    async def generate_stream(
        self,
        prompt: str,
        max_tokens: int = 65536,
    ) -> AsyncIterator[str]:
        """Stream text deltas for a plain-text prompt.

        Wraps the SDK's synchronous ``generate_content_stream`` iterator and
        pumps it across ``asyncio.to_thread`` so the blocking network reads never
        stall the event loop. Yields each chunk's ``.text`` as it arrives.

        Note: unlike :meth:`generate`, streaming does not retry mid-stream —
        transient failures before the first token surface as exceptions to the
        caller (the router turns them into an ``event: error``).
        """
        config = types.GenerateContentConfig(max_output_tokens=max_tokens)
        async for chunk in self.generate_content_stream(
            contents=prompt, config=config
        ):
            yield chunk

    async def generate_content_stream(
        self,
        contents: Any,
        config: Optional[types.GenerateContentConfig] = None,
    ) -> AsyncIterator[str]:
        """Stream text deltas for arbitrary ``contents`` (text or multimodal).

        Used by both the text and vision agents. ``contents`` is passed straight
        through to the SDK (a string, or a list of ``types.Part`` for image +
        text). Yields the ``.text`` of each streamed chunk (skipping empty ones).
        """
        logger.debug("Opening Gemini stream: model=%s", self.model)

        def _open_stream():
            return self.client.models.generate_content_stream(
                model=self.model,
                contents=contents,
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

    async def generate_structured(
        self,
        prompt: str,
        schema: Type[T],
        max_tokens: int = 65536,
        max_retries: int = 3,
    ) -> T:
        """
        Generate structured output parsed directly into a Pydantic model.

        Args:
            prompt: The prompt to send to the model
            schema: Pydantic model class to parse the response into
            max_tokens: Maximum output tokens
            max_retries: Number of retries for transient errors

        Returns:
            Instance of the provided Pydantic schema
        """
        config = types.GenerateContentConfig(
            max_output_tokens=max_tokens,
            response_mime_type="application/json",
            response_json_schema=schema.model_json_schema(),
        )

        logger.debug(
            "Sending structured request to Gemini API: model=%s, schema=%s",
            self.model,
            schema.__name__,
        )

        response = await self._call_with_retry(prompt, config, max_retries)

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

    async def _call_with_retry(
        self,
        prompt: str,
        config: types.GenerateContentConfig,
        max_retries: int,
    ) -> GeminiResponse:
        """Execute the API call with exponential backoff retry logic."""
        last_error: Optional[Exception] = None

        for attempt in range(max_retries):
            try:
                response = await asyncio.to_thread(
                    self.client.models.generate_content,
                    model=self.model,
                    contents=prompt,
                    config=config,
                )

                usage = response.usage_metadata
                prompt_tokens = getattr(usage, "prompt_token_count", None)
                completion_tokens = getattr(usage, "candidates_token_count", None)
                cached_tokens = getattr(usage, "cached_content_token_count", None)

                logger.info(
                    "Gemini response received: prompt_tokens=%s, completion_tokens=%s, cached=%s",
                    prompt_tokens,
                    completion_tokens,
                    cached_tokens,
                )

                return GeminiResponse(
                    text=response.text,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    cached_tokens=cached_tokens,
                )

            except Exception as e:
                last_error = e
                error_str = str(e)

                # Retry on rate limit or transient errors
                if "429" in error_str or "503" in error_str or "timeout" in error_str.lower():
                    wait_time = (2 ** attempt) + random.uniform(0, 1)
                    logger.warning(
                        "Transient error on attempt %d/%d: %s. Retrying in %.1fs",
                        attempt + 1,
                        max_retries,
                        error_str[:200],
                        wait_time,
                    )
                    await asyncio.sleep(wait_time)
                else:
                    logger.error("Gemini API error (non-retryable): %s", error_str[:500])
                    raise

        if last_error:
            raise last_error
        raise RuntimeError("Max retries exhausted with no response")

