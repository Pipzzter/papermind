from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr


class SubjectBase(BaseModel):
    name: str
    slug: str
    description: Optional[str] = None


class SubjectCreate(SubjectBase):
    is_global: bool = False


class SubjectUpdate(BaseModel):
    """Partial update for a subject. All fields optional; unset fields are
    left untouched (use ``model_dump(exclude_unset=True)`` on the router side).
    """

    name: Optional[str] = None
    description: Optional[str] = None
    is_global: Optional[bool] = None


class SubjectResponse(SubjectBase):
    id: int
    created_at: datetime
    document_count: int = 0
    is_global: bool = False
    is_owner: bool = False
    member_count: int = 0
    is_subscribed: bool = False

    model_config = {"from_attributes": True}


class SubjectListResponse(BaseModel):
    subjects: list[SubjectResponse]


class MemberAddRequest(BaseModel):
    """Request body for POST /subjects/{subject_id}/members."""

    email: EmailStr

