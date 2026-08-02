"""
Provider-neutral LLM interface
==============================

The contract every AI provider plugs into. Nothing above this layer (agents,
ingestion, study generation) may import a vendor SDK — they take a
:class:`BaseLLMClient` and speak in the neutral types defined here.

Three shapes cover every AI step in the app:

* **text**        — ``generate`` / ``generate_stream``
* **structured**  — ``generate_structured`` (a Pydantic model out)
* **multimodal**  — ``generate_content`` / ``generate_content_stream`` over a
  list of :class:`TextPart` / :class:`ImagePart`, optionally with a schema

Providers translate these into their own SDK calls. Adding a third provider
means implementing this ABC and registering it in ``orchestrator.py`` — no call
site changes.
"""

from __future__ import annotations

import asyncio
import logging
import random
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import (
    Any,
    AsyncIterator,
    Awaitable,
    Callable,
    ClassVar,
    Optional,
    Sequence,
    Type,
    TypeVar,
    Union,
)

from pydantic import BaseModel

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class AIProvider(str, Enum):
    """The AI backends this app can talk to.

    A ``str`` enum so it serialises straight to JSON and compares equal to the
    plain strings stored in the database / sent by the frontend.
    """

    GEMINI = "gemini"
    OPENAI = "openai"

    @classmethod
    def parse(cls, value: object) -> Optional["AIProvider"]:
        """Best-effort coercion of user/DB input to a provider (``None`` if bad)."""
        if isinstance(value, cls):
            return value
        if not isinstance(value, str):
            return None
        try:
            return cls(value.strip().lower())
        except ValueError:
            return None


#: Human-facing labels, used in error messages and mirrored by the frontend.
PROVIDER_LABELS: dict[AIProvider, str] = {
    AIProvider.GEMINI: "Google Gemini",
    AIProvider.OPENAI: "OpenAI",
}


# --------------------------------------------------------------------------- #
# Neutral content parts (multimodal)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class TextPart:
    """A plain-text span of a multimodal prompt."""

    text: str


@dataclass(frozen=True)
class ImagePart:
    """An inline image (raw bytes + MIME type) in a multimodal prompt."""

    data: bytes
    mime_type: str = "image/png"


ContentPart = Union[TextPart, ImagePart]
#: What every multimodal entry point accepts: a bare string or ordered parts.
Content = Union[str, Sequence[ContentPart]]


def as_parts(contents: Content) -> list[ContentPart]:
    """Normalize ``Content`` to a list of parts (a bare string becomes one part)."""
    if isinstance(contents, str):
        return [TextPart(text=contents)]
    return list(contents)


class LLMResponse(BaseModel):
    """A completed (non-streamed) generation plus token accounting.

    ``cached_tokens`` is reported by both providers for prompt-cache hits; it
    stays ``None`` when a provider does not surface it.
    """

    text: str
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    cached_tokens: Optional[int] = None


# --------------------------------------------------------------------------- #
# Shared retry
# --------------------------------------------------------------------------- #
#: Substrings that mark a transient failure worth retrying on either provider.
#: Kept as strings because both SDKs surface status codes inside exception text.
TRANSIENT_MARKERS: tuple[str, ...] = (
    "429",
    "500",
    "502",
    "503",
    "504",
    "timeout",
    "timed out",
    "unavailable",
    "overloaded",
    "rate limit",
    "connection error",
)


def is_transient_error(exc: BaseException) -> bool:
    """Whether ``exc`` looks like a retryable API/network blip."""
    return any(marker in str(exc).lower() for marker in TRANSIENT_MARKERS)


async def call_with_retry(
    operation: Callable[[], Awaitable[Any]],
    *,
    max_retries: int,
    what: str,
) -> Any:
    """Run ``operation`` with exponential backoff on transient failures.

    Non-transient errors (bad key, quota exhausted, malformed request) raise
    immediately rather than burning the retry budget. Shared by every provider
    so backoff behaviour cannot drift between them.
    """
    last_error: Optional[BaseException] = None

    for attempt in range(max_retries):
        try:
            return await operation()
        except Exception as exc:  # noqa: BLE001 - classified then re-raised
            last_error = exc
            if not is_transient_error(exc):
                logger.error("%s failed (non-retryable): %s", what, str(exc)[:500])
                raise
            wait_time = (2**attempt) + random.uniform(0, 1)
            logger.warning(
                "Transient error on %s, attempt %d/%d: %s. Retrying in %.1fs",
                what,
                attempt + 1,
                max_retries,
                str(exc)[:200],
                wait_time,
            )
            await asyncio.sleep(wait_time)

    if last_error:
        raise last_error
    raise RuntimeError(f"{what}: max retries exhausted with no response")


# --------------------------------------------------------------------------- #
# The provider contract
# --------------------------------------------------------------------------- #
class BaseLLMClient(ABC):
    """What every provider must implement.

    Instances are cheap and stateless beyond their model name + credentials, so
    call sites construct one per request rather than sharing a global.
    """

    #: Which provider this client speaks to (set by each subclass).
    provider: ClassVar[AIProvider]

    #: The resolved model id in use (e.g. ``gpt-5.6-terra``).
    model: str

    # -- text ---------------------------------------------------------------- #
    @abstractmethod
    async def generate(
        self,
        prompt: str,
        max_tokens: int = 65536,
        max_retries: int = 3,
    ) -> LLMResponse:
        """Generate a complete text response for ``prompt``."""

    @abstractmethod
    async def generate_stream(
        self,
        prompt: str,
        max_tokens: int = 65536,
    ) -> AsyncIterator[str]:
        """Yield text deltas for ``prompt`` as they arrive.

        Streaming does not retry mid-stream: a transient failure before the
        first token surfaces to the caller (routers turn it into an SSE
        ``event: error``).
        """

    # -- structured ---------------------------------------------------------- #
    @abstractmethod
    async def generate_structured(
        self,
        prompt: str,
        schema: Type[T],
        max_tokens: int = 65536,
        max_retries: int = 3,
    ) -> T:
        """Generate JSON constrained to ``schema`` and parse it into that model."""

    # -- multimodal ---------------------------------------------------------- #
    @abstractmethod
    async def generate_content(
        self,
        contents: Content,
        *,
        max_tokens: int = 8192,
        schema: Optional[Type[BaseModel]] = None,
        max_retries: int = 3,
    ) -> LLMResponse:
        """Generate from mixed text/image ``contents``.

        When ``schema`` is given the reply is JSON constrained to it (the caller
        still parses ``LLMResponse.text``, so a lenient parser can tolerate
        provider quirks — see ``vision_chunker``).
        """

    @abstractmethod
    async def generate_content_stream(
        self,
        contents: Content,
        *,
        max_tokens: int = 8192,
    ) -> AsyncIterator[str]:
        """Yield text deltas for mixed text/image ``contents``."""

    # -- introspection ------------------------------------------------------- #
    def describe(self) -> str:
        """``"openai/gpt-5.6-terra"`` — for logs and error messages."""
        return f"{self.provider.value}/{self.model}"
