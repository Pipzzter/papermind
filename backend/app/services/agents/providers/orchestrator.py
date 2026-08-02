"""
Model orchestrator
==================

The single place that answers "which provider runs this AI step, with which
key?". Every AI surface (chat, page chat, ingestion, study generation, grading)
resolves through here, so provider selection can never drift between features.

Resolution order for one request:

1. an explicit ``requested`` provider (the frontend picker), if the user holds a
   usable key for it — otherwise a **422**, so a stale picker fails loudly
   instead of silently answering with the other model;
2. the user's stored default (``users.ai_provider``), if usable;
3. the single provider they do have a key for;
4. no key at all -> **403** telling them to add one.

**Embeddings are deliberately not part of this.** They always run on the
server's OpenAI key (see ``services/ingestion/embedder.py``) because every vector
in the database must come from one model to be comparable — a per-user choice
there would corrupt the index.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Optional

from fastapi import HTTPException, status

from app.core.security import decrypt_secret
from app.models.user import User
from app.services.agents.providers.base import (
    PROVIDER_LABELS,
    AIProvider,
    BaseLLMClient,
)
from app.services.agents.providers.gemini import GeminiClient, validate_gemini_key
from app.services.agents.providers.openai_provider import (
    OpenAIClient,
    validate_openai_key,
)

logger = logging.getLogger(__name__)

#: Shown when the caller holds no usable key for any provider (403).
AI_KEY_REQUIRED_DETAIL = (
    "Add a Gemini or OpenAI API key in your profile to chat and upload."
)

#: Shown when a specific provider was requested but its key is missing (422).
def _provider_key_missing_detail(provider: AIProvider) -> str:
    return (
        f"No {PROVIDER_LABELS[provider]} API key is set on your profile. "
        "Add one in your profile or pick a different model."
    )


#: Maps a provider to the ``User`` column holding that provider's encrypted key.
_KEY_COLUMNS: dict[AIProvider, str] = {
    AIProvider.GEMINI: "gemini_api_key_encrypted",
    AIProvider.OPENAI: "openai_api_key_encrypted",
}

#: Tie-breaker when a user has several keys and no stored default.
_PREFERENCE_ORDER: tuple[AIProvider, ...] = (AIProvider.OPENAI, AIProvider.GEMINI)


@dataclass(frozen=True)
class ResolvedAI:
    """A provider plus the decrypted key to call it with."""

    provider: AIProvider
    api_key: str


# --------------------------------------------------------------------------- #
# Key lookup
# --------------------------------------------------------------------------- #
def get_user_key(user: User, provider: AIProvider) -> Optional[str]:
    """Return ``user``'s decrypted key for ``provider``, or ``None``.

    ``None`` also covers a stored key that can no longer be decrypted (e.g. the
    ``ENCRYPTION_KEY`` was rotated): ``decrypt_secret`` returns ``None`` there,
    and treating that as "no key" prompts the user to re-enter it rather than
    surfacing a 500.
    """
    encrypted = getattr(user, _KEY_COLUMNS[provider], None)
    if not encrypted:
        return None
    return decrypt_secret(encrypted)


def available_providers(user: User) -> list[AIProvider]:
    """Every provider ``user`` holds a usable key for, in preference order."""
    return [p for p in _PREFERENCE_ORDER if get_user_key(user, p)]


def default_provider(user: User) -> Optional[AIProvider]:
    """The provider that would run an unqualified request for ``user``.

    Their stored preference when it is still usable, else their only/first
    available key, else ``None``.
    """
    usable = available_providers(user)
    if not usable:
        return None
    stored = AIProvider.parse(getattr(user, "ai_provider", None))
    if stored in usable:
        return stored
    return usable[0]


# --------------------------------------------------------------------------- #
# Resolution
# --------------------------------------------------------------------------- #
def require_ai_credentials(
    user: User, requested: object = None
) -> ResolvedAI:
    """Resolve the provider + key for one AI request, or raise.

    Raises **422** when ``requested`` names a provider the user has no key for
    (a stale picker), and **403** when they hold no usable key at all.
    """
    wanted = AIProvider.parse(requested)
    if requested and wanted is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unknown AI provider '{requested}'.",
        )

    if wanted is not None:
        key = get_user_key(user, wanted)
        if not key:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=_provider_key_missing_detail(wanted),
            )
        return ResolvedAI(provider=wanted, api_key=key)

    resolved = default_provider(user)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=AI_KEY_REQUIRED_DETAIL,
        )
    key = get_user_key(user, resolved)
    if not key:  # pragma: no cover - default_provider already checked usability
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=AI_KEY_REQUIRED_DETAIL,
        )
    return ResolvedAI(provider=resolved, api_key=key)


# --------------------------------------------------------------------------- #
# Client construction
# --------------------------------------------------------------------------- #
def build_client(
    provider: AIProvider | str | None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
) -> BaseLLMClient:
    """Construct the client for ``provider`` (defaults to Gemini if unparseable).

    Kept forgiving on purpose: background workers reload a provider name from the
    database, and an unrecognised value should degrade to a working client rather
    than crash a queued job.
    """
    resolved = AIProvider.parse(provider) or AIProvider.GEMINI
    if resolved is AIProvider.OPENAI:
        return OpenAIClient(model=model, api_key=api_key)
    return GeminiClient(model=model, api_key=api_key)


def client_for_user(
    user: User, requested: object = None, model: Optional[str] = None
) -> BaseLLMClient:
    """Resolve ``user``'s provider and return a ready-to-call client."""
    resolved = require_ai_credentials(user, requested)
    return build_client(resolved.provider, resolved.api_key, model)


# --------------------------------------------------------------------------- #
# Key validation
# --------------------------------------------------------------------------- #
def validate_key_sync(provider: AIProvider, api_key: str) -> None:
    """Verify ``api_key`` against ``provider``; raise on failure. Blocking."""
    if provider is AIProvider.OPENAI:
        validate_openai_key(api_key)
    else:
        validate_gemini_key(api_key)


async def validate_key(provider: AIProvider, api_key: str) -> None:
    """Async wrapper around :func:`validate_key_sync` (offloads the blocking call)."""
    await asyncio.to_thread(validate_key_sync, provider, api_key)
