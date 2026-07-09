from datetime import datetime
from typing import Annotated, Optional

from pydantic import BaseModel, StringConstraints

# --------------------------------------------------------------------------- #
# Validation cap (Session 5, mirroring the Space caps in ``schemas/subject.py``).
#
# Applied to the INPUT schemas (``FolderCreate`` / ``FolderUpdate``) only — the
# response model stays permissive so any pre-existing row (DB ``String(255)``)
# always serializes. ``strip_whitespace`` trims surrounding whitespace and
# ``min_length=1`` rejects blank/whitespace-only names (the router previously
# stored the raw value with no cap or strip).
# --------------------------------------------------------------------------- #
FolderName = Annotated[
    str, StringConstraints(min_length=1, max_length=200, strip_whitespace=True)
]


class FolderResponse(BaseModel):
    id: int
    subject_id: int
    parent_id: Optional[int] = None
    name: str
    created_at: datetime

    model_config = {"from_attributes": True}


class FolderListResponse(BaseModel):
    folders: list[FolderResponse]


class FolderCreate(BaseModel):
    """Request body for POST /subjects/{subject_id}/folders."""

    name: FolderName
    parent_id: Optional[int] = None


class FolderUpdate(BaseModel):
    """Request body for PATCH /folders/{folder_id} — rename and/or move.

    Both fields are optional. ``parent_id`` may be explicitly ``null`` to move
    the folder to the subject root; a non-null parent must be in the same
    subject and must not create a cycle. ``name`` (when provided) carries the
    same 1..200 cap + whitespace-strip as create.
    """

    name: Optional[FolderName] = None
    parent_id: Optional[int] = None
