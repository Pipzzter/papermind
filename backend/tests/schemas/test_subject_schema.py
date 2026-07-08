"""Validation caps on the Space (Subject) input schemas — CONTRACTS C4.

Pure schema tests (no DB), so they run regardless of Postgres availability.
Caps live on the request bodies (``SubjectCreate`` / ``SubjectUpdate``); the
response model stays permissive so pre-existing rows always serialize.
"""

import pytest
from app.schemas.subject import SubjectCreate, SubjectUpdate
from pydantic import ValidationError


# --- SubjectCreate: name ---------------------------------------------------- #


def test_create_strips_whitespace_and_accepts_valid():
    s = SubjectCreate(name="  Linear Algebra  ", slug="linear-algebra")
    assert s.name == "Linear Algebra"  # surrounding whitespace trimmed
    assert s.slug == "linear-algebra"
    assert s.description is None
    assert s.is_global is False


def test_create_rejects_blank_or_whitespace_name():
    with pytest.raises(ValidationError):
        SubjectCreate(name="", slug="ok")
    with pytest.raises(ValidationError):
        SubjectCreate(name="   ", slug="ok")  # -> "" after strip, fails min_length


def test_create_accepts_max_length_name():
    s = SubjectCreate(name="a" * 200, slug="ok")
    assert len(s.name) == 200


def test_create_rejects_overlong_name():
    with pytest.raises(ValidationError):
        SubjectCreate(name="a" * 201, slug="ok")


# --- SubjectCreate: slug ---------------------------------------------------- #


@pytest.mark.parametrize(
    "good",
    ["a", "a-b", "linear-algebra", "cs101", "2024-notes"],
)
def test_create_accepts_valid_slugs(good):
    assert SubjectCreate(name="ok", slug=good).slug == good


@pytest.mark.parametrize(
    "bad",
    ["", "Has Space", "UPPER", "under_score", "slash/es", "dot.dot", "emoji😀"],
)
def test_create_rejects_bad_slugs(bad):
    with pytest.raises(ValidationError):
        SubjectCreate(name="ok", slug=bad)


def test_create_rejects_overlong_slug():
    # Matches the character class but exceeds max_length=200.
    with pytest.raises(ValidationError):
        SubjectCreate(name="ok", slug="a" * 201)


# --- SubjectCreate: description --------------------------------------------- #


def test_create_accepts_max_length_description():
    s = SubjectCreate(name="ok", slug="ok", description="d" * 2000)
    assert len(s.description) == 2000


def test_create_rejects_overlong_description():
    with pytest.raises(ValidationError):
        SubjectCreate(name="ok", slug="ok", description="d" * 2001)


# --- SubjectUpdate ---------------------------------------------------------- #


def test_update_is_fully_partial():
    assert SubjectUpdate().model_dump(exclude_unset=True) == {}
    assert SubjectUpdate(is_global=True).model_dump(exclude_unset=True) == {
        "is_global": True
    }


def test_update_strips_and_caps_name():
    assert SubjectUpdate(name="  Renamed  ").name == "Renamed"
    with pytest.raises(ValidationError):
        SubjectUpdate(name="a" * 201)
    with pytest.raises(ValidationError):
        SubjectUpdate(name="   ")


def test_update_caps_description():
    with pytest.raises(ValidationError):
        SubjectUpdate(description="d" * 2001)


def test_update_has_no_slug_field():
    # Slugs are immutable after creation; an extra slug is ignored, not applied.
    assert "slug" not in SubjectUpdate(slug="x").model_dump(exclude_unset=True)
