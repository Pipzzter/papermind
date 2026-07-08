from datetime import datetime

from app.db.base import Base
from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text
from sqlalchemy.sql import func


class User(Base):
    __tablename__ = "users"

    id: int = Column(Integer, primary_key=True, index=True)
    email: str = Column(String(255), unique=True, nullable=False, index=True)
    hashed_password: str = Column(String(255), nullable=False)
    full_name: str = Column(String(255), nullable=True)
    # User's own Gemini API key, encrypted at rest (Fernet). Nullable until set.
    gemini_api_key_encrypted: str = Column(Text, nullable=True)
    # Admins may publish global content and list all users. Bootstrapped from the
    # ADMIN_EMAILS setting on register/login (see services/auth.py).
    is_admin: bool = Column(
        Boolean, nullable=False, server_default="false", default=False
    )
    created_at: datetime = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: datetime = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    def set_password(self, password_hash: str) -> None:
        self.hashed_password = password_hash
