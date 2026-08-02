"""Unit tests for the provider abstraction (``app.services.agents.providers``).

These cover the seam every AI step now goes through, so a regression here would
silently mis-route or mis-encode *every* LLM call in the app. No network: both
SDKs are stubbed, which is the point — the translation layer is what is under
test, not the vendors.
"""

import asyncio
import base64

import pytest
from app.services.agents.providers import (
    AIProvider,
    GeminiClient,
    ImagePart,
    OpenAIClient,
    TextPart,
    as_parts,
    build_client,
    call_with_retry,
    is_transient_error,
)
from app.services.agents.providers.base import LLMResponse
from app.services.agents.providers.openai_provider import _budget

# --------------------------------------------------------------------------- #
# AIProvider
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("gemini", AIProvider.GEMINI),
        ("openai", AIProvider.OPENAI),
        ("OpenAI", AIProvider.OPENAI),
        ("  GEMINI  ", AIProvider.GEMINI),
        (AIProvider.OPENAI, AIProvider.OPENAI),
        ("anthropic", None),
        ("", None),
        (None, None),
        (17, None),
    ],
)
def test_provider_parse(raw, expected):
    """Parsing is forgiving about case/whitespace and never raises on junk.

    It must return None (not raise) for unknown input: values arrive from the
    database and from request bodies, and the caller decides the status code.
    """
    assert AIProvider.parse(raw) is expected


def test_provider_is_a_string_enum():
    """The enum compares equal to the plain strings stored in the DB / JSON."""
    assert AIProvider.OPENAI == "openai"
    assert AIProvider.OPENAI.value == "openai"


# --------------------------------------------------------------------------- #
# Content parts
# --------------------------------------------------------------------------- #


def test_as_parts_wraps_a_bare_string():
    assert as_parts("hello") == [TextPart(text="hello")]


def test_as_parts_passes_through_a_sequence():
    parts = [TextPart(text="a"), ImagePart(data=b"x", mime_type="image/png")]
    assert as_parts(parts) == parts


# --------------------------------------------------------------------------- #
# Transient-error classification + retry
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "message",
    ["429 Too Many Requests", "503 unavailable", "Request timed out", "rate limit"],
)
def test_transient_errors_are_recognised(message):
    assert is_transient_error(Exception(message)) is True


@pytest.mark.parametrize(
    "message", ["API key not valid", "400 invalid argument", "quota exceeded"]
)
def test_non_transient_errors_are_not_retried(message):
    assert is_transient_error(Exception(message)) is False


@pytest.mark.asyncio
async def test_call_with_retry_recovers_from_a_transient_failure(monkeypatch):
    """A 429 then success returns the success — and actually sleeps between."""
    monkeypatch.setattr(asyncio, "sleep", _instant_sleep)
    attempts = []

    async def _flaky():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("429 rate limit")
        return "ok"

    result = await call_with_retry(_flaky, max_retries=3, what="test")
    assert result == "ok"
    assert len(attempts) == 2


@pytest.mark.asyncio
async def test_call_with_retry_reraises_non_transient_immediately(monkeypatch):
    """A bad key must fail fast, not burn the whole retry budget on a dead call."""
    monkeypatch.setattr(asyncio, "sleep", _instant_sleep)
    attempts = []

    async def _bad_key():
        attempts.append(1)
        raise RuntimeError("API key not valid")

    with pytest.raises(RuntimeError, match="API key not valid"):
        await call_with_retry(_bad_key, max_retries=3, what="test")
    assert len(attempts) == 1


@pytest.mark.asyncio
async def test_call_with_retry_gives_up_after_max_retries(monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", _instant_sleep)
    attempts = []

    async def _always_429():
        attempts.append(1)
        raise RuntimeError("429")

    with pytest.raises(RuntimeError):
        await call_with_retry(_always_429, max_retries=3, what="test")
    assert len(attempts) == 3


async def _instant_sleep(_seconds):
    """Replacement for ``asyncio.sleep`` so backoff tests do not really wait."""
    return None


# --------------------------------------------------------------------------- #
# OpenAI translation
# --------------------------------------------------------------------------- #


def test_openai_encodes_a_bare_string_as_plain_content():
    assert OpenAIClient._to_messages("hi") == [{"role": "user", "content": "hi"}]


def test_openai_encodes_an_image_as_a_base64_data_uri():
    """Images must be inlined as data URIs — OpenAI has no typed image part."""
    png = b"\x89PNG\r\n\x1a\n"
    messages = OpenAIClient._to_messages(
        [TextPart(text="what is this?"), ImagePart(data=png, mime_type="image/png")]
    )
    blocks = messages[0]["content"]
    assert blocks[0] == {"type": "text", "text": "what is this?"}
    assert blocks[1]["type"] == "image_url"
    url = blocks[1]["image_url"]["url"]
    assert url.startswith("data:image/png;base64,")
    # Round-trips back to the exact bytes we were handed.
    assert base64.b64decode(url.split(",", 1)[1]) == png


def test_openai_preserves_part_order():
    """Order matters: the prompt's meaning depends on text/image sequence."""
    messages = OpenAIClient._to_messages(
        [
            ImagePart(data=b"a", mime_type="image/jpeg"),
            TextPart(text="second"),
        ]
    )
    kinds = [block["type"] for block in messages[0]["content"]]
    assert kinds == ["image_url", "text"]


def test_openai_rejects_an_unknown_part_type():
    with pytest.raises(TypeError):
        OpenAIClient._to_messages([object()])


def test_openai_token_budget_has_a_reasoning_floor():
    """GPT-5 spends part of the budget on hidden reasoning tokens.

    An 8192 cap sized for Gemini's visible output can be consumed entirely by
    reasoning, returning empty content — so small asks are raised to the floor.
    """
    assert _budget(8192) == 16384
    assert _budget(65536) == 65536
    assert _budget(10_000_000) == 128000


def test_openai_maps_a_completion_onto_the_neutral_dto():
    """Usage fields differ per vendor; the DTO must normalise them."""
    completion = _FakeCompletion(
        text="hello",
        prompt_tokens=11,
        completion_tokens=22,
        cached_tokens=5,
    )
    response = OpenAIClient._to_response(completion)
    assert isinstance(response, LLMResponse)
    assert response.text == "hello"
    assert response.prompt_tokens == 11
    assert response.completion_tokens == 22
    assert response.cached_tokens == 5


def test_openai_tolerates_a_null_content_completion():
    """A filtered/empty reply must surface as "" rather than blowing up."""
    assert OpenAIClient._to_response(_FakeCompletion(text=None)).text == ""


class _FakeCompletion:
    """Minimal stand-in for an OpenAI ChatCompletion object."""

    def __init__(
        self,
        text="",
        prompt_tokens=None,
        completion_tokens=None,
        cached_tokens=None,
    ):
        self.choices = [
            type("C", (), {"message": type("M", (), {"content": text})()})()
        ]
        self.usage = type(
            "U",
            (),
            {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "prompt_tokens_details": type(
                    "D", (), {"cached_tokens": cached_tokens}
                )(),
            },
        )()


# --------------------------------------------------------------------------- #
# Gemini translation
# --------------------------------------------------------------------------- #


def test_gemini_passes_a_bare_string_straight_through():
    """The SDK accepts a plain string; wrapping it would be needless work."""
    assert GeminiClient._to_sdk_contents("hi") == "hi"


def test_gemini_builds_typed_sdk_parts():
    parts = GeminiClient._to_sdk_contents(
        [TextPart(text="describe"), ImagePart(data=b"\x89PNG", mime_type="image/png")]
    )
    assert len(parts) == 2
    # google-genai models these as Part objects with inline_data / text set.
    assert getattr(parts[0], "text", None) == "describe"
    assert parts[1].inline_data.mime_type == "image/png"
    assert parts[1].inline_data.data == b"\x89PNG"


def test_gemini_rejects_an_unknown_part_type():
    with pytest.raises(TypeError):
        GeminiClient._to_sdk_contents([object()])


def test_gemini_config_adds_schema_constraints_only_when_asked():
    plain = GeminiClient._config(4096)
    assert plain.max_output_tokens == 4096
    assert plain.response_mime_type is None

    class _Schema(LLMResponse):
        pass

    constrained = GeminiClient._config(4096, _Schema)
    assert constrained.response_mime_type == "application/json"
    assert constrained.response_json_schema is not None


# --------------------------------------------------------------------------- #
# Dispatch
# --------------------------------------------------------------------------- #


def test_build_client_dispatches_on_provider():
    assert isinstance(build_client("openai", "sk-x"), OpenAIClient)
    assert isinstance(build_client("gemini", "k"), GeminiClient)
    assert isinstance(build_client(AIProvider.OPENAI, "sk-x"), OpenAIClient)


def test_build_client_falls_back_to_gemini_on_junk():
    """Background jobs reload a provider name from the DB.

    An unrecognised value should degrade to a working client rather than crash a
    queued ingestion job halfway through a document.
    """
    assert isinstance(build_client("wingdings", "k"), GeminiClient)
    assert isinstance(build_client(None, "k"), GeminiClient)


def test_build_client_honours_an_explicit_model():
    assert build_client("openai", "sk-x", model="gpt-4.1").model == "gpt-4.1"


def test_describe_identifies_provider_and_model():
    assert build_client("openai", "sk-x", model="gpt-5.6-terra").describe() == (
        "openai/gpt-5.6-terra"
    )


def test_clients_declare_their_provider():
    assert OpenAIClient.provider is AIProvider.OPENAI
    assert GeminiClient.provider is AIProvider.GEMINI
