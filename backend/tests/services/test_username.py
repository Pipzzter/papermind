"""Pure (DB-less) tests for the username validation helper.

Covers normalization, the 2..30 lowercase-alnum-with-internal-hyphens format,
leading/trailing-hyphen rejection, and the reserved-word set. Uniqueness
(``is_username_taken``) needs a session and is exercised via the router tests.
"""

import pytest
from app.services.username import (
    RESERVED_USERNAMES,
    UsernameError,
    normalize_username,
    validate_username,
)


def test_normalize_lowercases_and_strips():
    assert normalize_username("  AdA  ") == "ada"
    assert normalize_username("USER-1") == "user-1"
    assert normalize_username("") == ""
    assert normalize_username(None) == ""  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "good",
    ["ab", "ada", "a-b", "cs101", "2024-notes", "a1", "a" * 30],
)
def test_accepts_valid_usernames(good):
    assert validate_username(good) == good


def test_normalizes_before_validating():
    assert validate_username("  Ada-Lovelace  ") == "ada-lovelace"


@pytest.mark.parametrize(
    "bad",
    [
        "a",  # too short (min 2)
        "a" * 31,  # too long (max 30)
        "-ab",  # leading hyphen
        "ab-",  # trailing hyphen
        "Ab",  # uppercase (normalized away, so this actually passes) -> see note
        "a b",  # space
        "under_score",  # underscore not allowed
        "slash/es",
        "dot.dot",
        "emoji😀",
        "",  # empty
        "   ",  # whitespace only
    ],
)
def test_rejects_bad_usernames(bad):
    # NOTE: "Ab" normalizes to "ab" (valid), so exclude it from the reject set.
    if normalize_username(bad) == "ab":
        assert validate_username(bad) == "ab"
        return
    with pytest.raises(UsernameError):
        validate_username(bad)


def test_rejects_double_leading_or_internal_edge_hyphen_but_allows_internal():
    # Internal hyphens (including doubled) are allowed by the char class.
    assert validate_username("a--b") == "a--b"
    # But an edge hyphen is not.
    with pytest.raises(UsernameError):
        validate_username("-a")
    with pytest.raises(UsernameError):
        validate_username("a-")


@pytest.mark.parametrize("reserved", sorted(RESERVED_USERNAMES))
def test_rejects_reserved_words(reserved):
    with pytest.raises(UsernameError) as exc:
        validate_username(reserved)
    assert exc.value.code == "reserved"


def test_bad_format_carries_invalid_code():
    with pytest.raises(UsernameError) as exc:
        validate_username("a b")
    assert exc.value.code == "invalid"
