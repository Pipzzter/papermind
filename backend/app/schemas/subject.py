from datetime import datetime
from typing import Annotated, Optional

from pydantic import BaseModel, EmailStr, StringConstraints

from app.schemas.user import UserRef

# --------------------------------------------------------------------------- #
# Validation caps (CONTRACTS C4).
#
# These constrained types are applied to the INPUT schemas (``SubjectCreate`` /
# ``SubjectUpdate``) only — deliberately NOT to ``SubjectBase``/``SubjectResponse``.
# The response model is built from stored rows (DB ``String(255)``); a pre-existing
# row longer than the input cap must still serialize without a 500. Constraining
# only the request bodies gives the C4 protection (reject over-long/mis-formatted
# input) while keeping reads permissive. See CONTRACTS.md C4 (Session 2 note).
# --------------------------------------------------------------------------- #

# Space name: 1..200 chars, surrounding whitespace trimmed.
SpaceName = Annotated[
    str, StringConstraints(min_length=1, max_length=200, strip_whitespace=True)
]
# URL slug: up to 200 chars, lowercase letters / digits / hyphens only. The
# ``+`` in the pattern already enforces a non-empty value.
SpaceSlug = Annotated[
    str, StringConstraints(max_length=200, pattern=r"^[a-z0-9-]+$")
]
# Optional description: up to 2000 chars.
SpaceDescription = Annotated[str, StringConstraints(max_length=2000)]


class SubjectBase(BaseModel):
    name: str
    slug: str
    description: Optional[str] = None


class SubjectCreate(SubjectBase):
    # Redeclare with validation caps (C4). Overrides the permissive base fields
    # for the create request body only.
    name: SpaceName
    slug: SpaceSlug
    description: Optional[SpaceDescription] = None
    is_global: bool = False


class SubjectUpdate(BaseModel):
    """Partial update for a subject. All fields optional; unset fields are
    left untouched (use ``model_dump(exclude_unset=True)`` on the router side).

    ``name``/``description`` carry the same C4 validation caps as create; ``slug``
    is intentionally absent (slugs are immutable after creation).
    """

    name: Optional[SpaceName] = None
    description: Optional[SpaceDescription] = None
    is_global: Optional[bool] = None


class SubjectResponse(SubjectBase):
    id: int
    created_at: datetime
    document_count: int = 0
    is_global: bool = False
    is_owner: bool = False
    member_count: int = 0
    is_subscribed: bool = False
    # The owner's URL handle, used to build owner-scoped space links
    # (``/chat/<owner_username>/<slug>``). Null when the space has no owner
    # (owner deleted -> ON DELETE SET NULL) or the owner hasn't picked a handle.
    owner_username: Optional[str] = None
    # Full owner reference (CONTRACTS C4) — the shared UserRef shape for owner
    # chips on library / space / profile cards. Kept ALONGSIDE ``owner_username``
    # (which stays for URL building / backward compatibility). Null when unowned.
    owner: Optional[UserRef] = None

    model_config = {"from_attributes": True}


class SubjectListResponse(BaseModel):
    subjects: list[SubjectResponse]


class MemberAddRequest(BaseModel):
    """Request body for POST /subjects/{subject_id}/members."""

    email: EmailStr
