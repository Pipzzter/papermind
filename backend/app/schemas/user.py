from typing import Annotated, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserBase(BaseModel):
    email: EmailStr
    full_name: Optional[str] = None


class UserCreate(UserBase):
    # Enforce a minimum password length (8) and a sane maximum (128) to resist
    # trivially weak passwords while capping hashing cost / abuse.
    password: Annotated[str, Field(min_length=8, max_length=128)]


class UserRead(UserBase):
    id: int
    model_config = ConfigDict(from_attributes=True)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserProfile(BaseModel):
    """Response for GET /users/me."""

    id: int
    email: EmailStr
    full_name: Optional[str] = None
    has_gemini_key: bool
    is_admin: bool = False


class UserSummary(BaseModel):
    """Lightweight user representation for lists and member pickers."""

    id: int
    email: EmailStr
    full_name: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


class GeminiKeyUpdate(BaseModel):
    """Request body for PUT /users/me/gemini-key."""

    api_key: Annotated[str, Field(min_length=1)]


class GeminiKeyStatus(BaseModel):
    """Response confirming the key state."""

    has_gemini_key: bool
