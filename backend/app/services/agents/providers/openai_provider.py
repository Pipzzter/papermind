"""
OpenAI provider
===============

:class:`BaseLLMClient` implemented over the official ``openai`` SDK's async
client. The model is configurable via ``OPENAI_MODEL`` (see ``app.core.config``);
it defaults to the newest general-purpose GPT-5 tier.

Three things differ from Gemini and are handled here so callers never see them:

* **Token budget.** GPT-5 models take ``max_completion_tokens`` (not
  ``max_tokens``) and spend part of that budget on hidden reasoning tokens. A
  budget sized for Gemini's visible output can therefore come back empty, so we
  raise every request to at least :data:`_MIN_COMPLETION_TOKENS`.
* **Structured output.** ``chat.completions.parse`` converts a Pydantic model
  into a *strict* JSON schema, which OpenAI enforces during decoding. Strict mode
  requires every property to be listed as required and forbids extra keys; the
  SDK's converter handles that translation for us.
* **Images.** Inline bytes are sent as ``image_url`` data URIs rather than
  typed parts.
"""

from __future__ import annotations

import base64
import logging
from typing import Any, AsyncIterator, ClassVar, Optional, Type

from openai import AsyncOpenAI, OpenAI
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

#: Floor for ``max_completion_tokens``. GPT-5 tiers bill hidden reasoning tokens
#: against the same budget, so a small cap (e.g. the 8192 the vision chunker asks
#: for) can be consumed entirely by reasoning and return empty content.
_MIN_COMPLETION_TOKENS = 16384

#: OpenAI's hard ceiling on output tokens for the GPT-5 family.
_MAX_COMPLETION_TOKENS = 128000


def _budget(max_tokens: int) -> int:
    """Clamp a caller's token budget into OpenAI's usable range."""
    return max(_MIN_COMPLETION_TOKENS, min(max_tokens, _MAX_COMPLETION_TOKENS))


class OpenAIClient(BaseLLMClient):
    """OpenAI chat models via the official async SDK.

    Usage:
        client = OpenAIClient(api_key=key)
        response = await client.generate("Your prompt here")
        structured = await client.generate_structured("Your prompt", MySchema)
    """

    provider: ClassVar[AIProvider] = AIProvider.OPENAI

    def __init__(
        self,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
    ) -> None:
        settings = get_settings()
        self.model = model or settings.openai_model
        self.client = AsyncOpenAI(api_key=api_key or settings.openai_api_key)

    # -- helpers ------------------------------------------------------------- #
    @staticmethod
    def _to_messages(contents: Content) -> list[dict[str, Any]]:
        """Translate neutral parts into a single OpenAI ``user`` message.

        A bare string becomes plain string content; mixed parts become the
        list-of-blocks form, with images inlined as base64 data URIs.
        """
        if isinstance(contents, str):
            return [{"role": "user", "content": contents}]

        blocks: list[dict[str, Any]] = []
        for part in as_parts(contents):
            if isinstance(part, ImagePart):
                encoded = base64.b64encode(part.data).decode("ascii")
                blocks.append(
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{part.mime_type};base64,{encoded}"
                        },
                    }
                )
            elif isinstance(part, TextPart):
                blocks.append({"type": "text", "text": part.text})
            else:  # pragma: no cover - guarded by the ContentPart union
                raise TypeError(f"Unsupported content part: {type(part)!r}")
        return [{"role": "user", "content": blocks}]

    @staticmethod
    def _to_response(completion: Any) -> LLMResponse:
        """Map an OpenAI completion onto the neutral DTO."""
        choice = completion.choices[0] if completion.choices else None
        text = (getattr(choice.message, "content", None) if choice else None) or ""

        usage = getattr(completion, "usage", None)
        prompt_tokens = getattr(usage, "prompt_tokens", None)
        completion_tokens = getattr(usage, "completion_tokens", None)
        details = getattr(usage, "prompt_tokens_details", None)
        cached_tokens = getattr(details, "cached_tokens", None)

        return LLMResponse(
            text=text,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cached_tokens=cached_tokens,
        )

    async def _complete(
        self,
        messages: list[dict[str, Any]],
        max_tokens: int,
        max_retries: int,
        *,
        schema: Optional[Type[BaseModel]] = None,
    ) -> LLMResponse:
        """One chat completion with shared backoff, mapped to the DTO."""

        async def _once() -> LLMResponse:
            kwargs: dict[str, Any] = {
                "model": self.model,
                "messages": messages,
                "max_completion_tokens": _budget(max_tokens),
            }
            if schema is None:
                completion = await self.client.chat.completions.create(**kwargs)
            else:
                # ``parse`` derives a strict JSON schema from the Pydantic model
                # and enforces it during decoding.
                completion = await self.client.chat.completions.parse(
                    response_format=schema, **kwargs
                )

            response = self._to_response(completion)
            logger.info(
                "OpenAI response received: model=%s, prompt_tokens=%s, "
                "completion_tokens=%s, cached=%s",
                self.model,
                response.prompt_tokens,
                response.completion_tokens,
                response.cached_tokens,
            )
            return response

        return await call_with_retry(
            _once, max_retries=max_retries, what=f"OpenAI {self.model}"
        )

    async def _stream(
        self, messages: list[dict[str, Any]], max_tokens: int
    ) -> AsyncIterator[str]:
        """Yield content deltas from a streamed chat completion."""
        logger.debug("Opening OpenAI stream: model=%s", self.model)
        stream = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            max_completion_tokens=_budget(max_tokens),
            stream=True,
        )
        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = getattr(chunk.choices[0].delta, "content", None)
            if delta:
                yield delta

    # -- text ---------------------------------------------------------------- #
    async def generate(
        self,
        prompt: str,
        max_tokens: int = 65536,
        max_retries: int = 3,
    ) -> LLMResponse:
        logger.debug("Sending request to OpenAI API: model=%s", self.model)
        return await self._complete(
            self._to_messages(prompt), max_tokens, max_retries
        )

    async def generate_stream(
        self,
        prompt: str,
        max_tokens: int = 65536,
    ) -> AsyncIterator[str]:
        async for delta in self._stream(self._to_messages(prompt), max_tokens):
            yield delta

    # -- structured ---------------------------------------------------------- #
    async def generate_structured(
        self,
        prompt: str,
        schema: Type[T],
        max_tokens: int = 65536,
        max_retries: int = 3,
    ) -> T:
        logger.debug(
            "Sending structured request to OpenAI API: model=%s, schema=%s",
            self.model,
            schema.__name__,
        )
        response = await self._complete(
            self._to_messages(prompt), max_tokens, max_retries, schema=schema
        )

        if not response.text:
            raise ValueError(
                f"OpenAI returned empty response for schema {schema.__name__}. "
                "This usually means the token budget was consumed by reasoning."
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
        return await self._complete(
            self._to_messages(contents), max_tokens, max_retries, schema=schema
        )

    async def generate_content_stream(
        self,
        contents: Content,
        *,
        max_tokens: int = 8192,
    ) -> AsyncIterator[str]:
        async for delta in self._stream(self._to_messages(contents), max_tokens):
            yield delta


def validate_openai_key(api_key: str, timeout_s: float = 5.0) -> None:
    """Make one cheap OpenAI call to verify ``api_key`` works; raise on failure.

    Blocking (uses the sync client) — call via ``asyncio.to_thread``, mirroring
    the Gemini validator.
    """
    client = OpenAI(api_key=api_key, timeout=timeout_s, max_retries=0)
    next(iter(client.models.list()), None)
