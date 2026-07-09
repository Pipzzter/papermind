"""Validation caps on the Folder input schemas (Session 5).

Pure schema tests (no DB), so they run regardless of Postgres availability.
Caps live on the request bodies (``FolderCreate`` / ``FolderUpdate``); the
response model (``FolderResponse``) stays permissive so pre-existing rows always
serialize (DB column is ``String(255)``).
"""

import pytest
from app.schemas.folder import FolderCreate, FolderResponse, FolderUpdate
from pydantic import ValidationError


# --- FolderCreate: name ----------------------------------------------------- #


def test_create_strips_whitespace_and_accepts_valid():
    f = FolderCreate(name="  Chapter 1  ")
    assert f.name == "Chapter 1"  # surrounding whitespace trimmed
    assert f.parent_id is None


def test_create_rejects_blank_or_whitespace_name():
    with pytest.raises(ValidationError):
        FolderCreate(name="")
    with pytest.raises(ValidationError):
        FolderCreate(name="   ")  # -> "" after strip, fails min_length


def test_create_accepts_max_length_name():
    f = FolderCreate(name="a" * 200)
    assert len(f.name) == 200


def test_create_rejects_overlong_name():
    with pytest.raises(ValidationError):
        FolderCreate(name="a" * 201)


# --- FolderUpdate ----------------------------------------------------------- #


def test_update_is_fully_partial():
    assert FolderUpdate().model_dump(exclude_unset=True) == {}
    # An explicit null parent_id (move to root) is preserved.
    assert FolderUpdate(parent_id=None).model_dump(exclude_unset=True) == {
        "parent_id": None
    }


def test_update_strips_and_caps_name():
    assert FolderUpdate(name="  Renamed  ").name == "Renamed"
    with pytest.raises(ValidationError):
        FolderUpdate(name="a" * 201)
    with pytest.raises(ValidationError):
        FolderUpdate(name="   ")


# --- FolderResponse stays permissive (reads must never 500) ----------------- #


def test_response_allows_overlong_name():
    from datetime import datetime, timezone

    r = FolderResponse(
        id=1,
        subject_id=1,
        parent_id=None,
        name="a" * 255,  # DB String(255) upper bound; must serialize fine
        created_at=datetime.now(timezone.utc),
    )
    assert len(r.name) == 255
