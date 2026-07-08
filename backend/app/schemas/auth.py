from typing import Annotated

from pydantic import BaseModel, Field


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class TokenPayload(BaseModel):
    sub: int
    exp: int


class GoogleAuthRequest(BaseModel):
    """Request body for POST /auth/google.

    ``credential`` is the Google ID token (a JWT) issued by Google Identity
    Services on the frontend "Sign in with Google" flow. The backend verifies it
    against ``GOOGLE_CLIENT_ID`` before trusting any claim.
    """

    credential: Annotated[str, Field(min_length=1)]
