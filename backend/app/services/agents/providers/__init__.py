"""
AI provider plugins
===================

Every LLM call in the app goes through :class:`BaseLLMClient`. Two providers
implement it — Gemini and OpenAI — and ``orchestrator`` decides which one runs a
given request based on the keys the user has stored plus their picker choice.

Import from this package (not from the provider modules) so call sites stay
vendor-agnostic::

    from app.services.agents.providers import client_for_user, ImagePart, TextPart

Embeddings are the one deliberate exception: they always use the server's OpenAI
key so every vector in the database is comparable. See
``app/services/ingestion/embedder.py``.
"""

from app.services.agents.providers.base import (
    PROVIDER_LABELS,
    TRANSIENT_MARKERS,
    AIProvider,
    BaseLLMClient,
    Content,
    ContentPart,
    ImagePart,
    LLMResponse,
    TextPart,
    as_parts,
    call_with_retry,
    is_transient_error,
)
from app.services.agents.providers.gemini import GeminiClient, validate_gemini_key
from app.services.agents.providers.openai_provider import (
    OpenAIClient,
    validate_openai_key,
)
from app.services.agents.providers.orchestrator import (
    AI_KEY_REQUIRED_DETAIL,
    ResolvedAI,
    available_providers,
    build_client,
    client_for_user,
    default_provider,
    get_user_key,
    require_ai_credentials,
    validate_key,
    validate_key_sync,
)

__all__ = [
    "AI_KEY_REQUIRED_DETAIL",
    "AIProvider",
    "BaseLLMClient",
    "Content",
    "ContentPart",
    "GeminiClient",
    "ImagePart",
    "LLMResponse",
    "OpenAIClient",
    "PROVIDER_LABELS",
    "ResolvedAI",
    "TRANSIENT_MARKERS",
    "TextPart",
    "as_parts",
    "available_providers",
    "build_client",
    "call_with_retry",
    "client_for_user",
    "default_provider",
    "get_user_key",
    "is_transient_error",
    "require_ai_credentials",
    "validate_gemini_key",
    "validate_key",
    "validate_key_sync",
    "validate_openai_key",
]
