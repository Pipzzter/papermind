from datetime import datetime
from typing import Optional

from pydantic import BaseModel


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

    name: str
    parent_id: Optional[int] = None


class FolderUpdate(BaseModel):
    """Request body for PATCH /folders/{folder_id} — rename and/or move.

    Both fields are optional. ``parent_id`` may be explicitly ``null`` to move
    the folder to the subject root; a non-null parent must be in the same
    subject and must not create a cycle.
    """

    name: Optional[str] = None
    parent_id: Optional[int] = None
