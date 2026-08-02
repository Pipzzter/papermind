"""
LLM client (compatibility shim)
===============================

This module used to *be* the Gemini client. It now re-exports the provider
package so older imports keep working:

    from app.services.agents.llm_client import GeminiClient

New code should import from the provider package instead, and should generally
take a :class:`~app.services.agents.providers.BaseLLMClient` rather than naming a
vendor::

    from app.services.agents.providers import AIProvider, build_client, client_for_user

``GeminiResponse`` is an alias of the provider-neutral
:class:`~app.services.agents.providers.LLMResponse`.
"""

from app.services.agents.providers import (
    AIProvider,
    BaseLLMClient,
    GeminiClient,
    LLMResponse,
    OpenAIClient,
    build_client,
)

#: Historical name for the neutral response DTO.
GeminiResponse = LLMResponse

__all__ = [
    "AIProvider",
    "BaseLLMClient",
    "GeminiClient",
    "GeminiResponse",
    "LLMResponse",
    "OpenAIClient",
    "build_client",
]
