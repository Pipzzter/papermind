"""Unit tests for GitHub URL normalization (DECISIONS D4, CONTRACTS C3).

Pure function — no DB. Covers the accepted forms (bare handle, @-handle, full
github.com URL with/without a trailing path, scheme-less host) and the rejected
forms (other host, invalid handle, empty path), plus the clearing behavior
(None/empty -> None).
"""

import pytest

from app.services.profile import (
    GITHUB_ERROR_DETAIL,
    GithubUrlError,
    normalize_github_url,
)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("ada", "https://github.com/ada"),
        ("@ada-lovelace", "https://github.com/ada-lovelace"),
        ("Torvalds", "https://github.com/Torvalds"),
        ("https://github.com/octocat", "https://github.com/octocat"),
        # A full URL with an extra path segment normalizes to just the handle.
        ("https://github.com/octocat/hello-world", "https://github.com/octocat"),
        ("http://github.com/octocat", "https://github.com/octocat"),
        ("https://www.github.com/octocat", "https://github.com/octocat"),
        # Scheme-less host is accepted (we prepend https://).
        ("github.com/octocat", "https://github.com/octocat"),
        # Trailing whitespace is trimmed.
        ("  ada  ", "https://github.com/ada"),
    ],
)
def test_normalize_accepts_and_canonicalizes(raw, expected):
    assert normalize_github_url(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_normalize_empty_clears(raw):
    assert normalize_github_url(raw) is None


@pytest.mark.parametrize(
    "raw",
    [
        "https://evil.com/x",
        "https://gitlab.com/ada",
        "bad handle!",
        "ada lovelace",
        "https://github.com/",  # no handle segment
        "https://github.com/bad handle",
        "a" * 40,  # exceeds the 39-char handle cap
    ],
)
def test_normalize_rejects_bad_input(raw):
    with pytest.raises(GithubUrlError):
        normalize_github_url(raw)


def test_error_message_is_the_contract_copy():
    try:
        normalize_github_url("https://evil.com/x")
    except GithubUrlError as exc:
        assert str(exc) == GITHUB_ERROR_DETAIL
    else:  # pragma: no cover
        pytest.fail("expected GithubUrlError")
