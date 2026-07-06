import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")


def _env_required(name: str) -> str:
    value = os.getenv(name)
    if value is None:
        raise RuntimeError(f"Missing required environment variable '{name}'")
    return value


def _env_required_int(name: str) -> int:
    raw_value = _env_required(name)
    try:
        return int(raw_value)
    except ValueError as exc:
        raise RuntimeError(f"Environment variable '{name}' must be an integer") from exc


def _env_optional(name: str) -> str | None:
    value = os.getenv(name)
    return value if value not in (None, "") else None


def _env_optional_int(name: str) -> int | None:
    raw_value = _env_optional(name)
    if raw_value is None:
        return None
    try:
        return int(raw_value)
    except ValueError as exc:
        raise RuntimeError(f"Environment variable '{name}' must be an integer") from exc


@dataclass(frozen=True)
class Settings:
    app_name: str = field(default_factory=lambda: _env_required("APP_NAME"))
    environment: str = field(default_factory=lambda: _env_required("ENVIRONMENT"))
    api_v1_prefix: str = field(default_factory=lambda: _env_required("API_V1_PREFIX"))
    database_url: str = field(default_factory=lambda: _env_required("DATABASE_URL"))
    postgres_server: str = field(
        default_factory=lambda: _env_required("POSTGRES_SERVER")
    )
    postgres_port: int = field(
        default_factory=lambda: _env_required_int("POSTGRES_PORT")
    )
    postgres_db: str = field(default_factory=lambda: _env_required("POSTGRES_DB"))
    postgres_user: str = field(default_factory=lambda: _env_required("POSTGRES_USER"))
    postgres_password: str = field(
        default_factory=lambda: _env_required("POSTGRES_PASSWORD")
    )
    # Redis is not required to boot — nothing currently depends on it. Kept as an
    # optional setting so future caching/background features can opt in.
    redis_url: str | None = field(default_factory=lambda: _env_optional("REDIS_URL"))
    secret_key: str = field(default_factory=lambda: _env_required("SECRET_KEY"))
    access_token_expire_minutes: int = field(
        default_factory=lambda: _env_required_int("ACCESS_TOKEN_EXPIRE_MINUTES")
    )
    jwt_algorithm: str = field(default_factory=lambda: _env_required("JWT_ALGORITHM"))
    # SMTP / email settings are optional — no outbound email is wired up yet, so
    # the app must boot without them configured.
    email_from: str | None = field(default_factory=lambda: _env_optional("EMAIL_FROM"))
    smtp_host: str | None = field(default_factory=lambda: _env_optional("SMTP_HOST"))
    smtp_port: int | None = field(
        default_factory=lambda: _env_optional_int("SMTP_PORT")
    )
    smtp_user: str | None = field(default_factory=lambda: _env_optional("SMTP_USER"))
    smtp_password: str | None = field(
        default_factory=lambda: _env_optional("SMTP_PASSWORD")
    )
    log_level: str = field(default_factory=lambda: _env_optional("LOG_LEVEL") or "INFO")

    # AI/LLM Settings
    # Per-user Gemini keys are the source of truth for chat/upload, so the
    # server-level key is optional (kept only as a convenience default).
    gemini_api_key: str | None = field(
        default_factory=lambda: _env_optional("GEMINI_API_KEY")
    )
    gemini_model: str = field(
        default_factory=lambda: _env_optional("GEMINI_MODEL") or "gemini-3.5-flash"
    )

    # Embedding model settings (local sentence-transformers)
    embedding_model: str = field(
        default_factory=lambda: _env_optional("EMBEDDING_MODEL") or "BAAI/bge-m3"
    )
    embedding_dimension: int = field(
        default_factory=lambda: int(_env_optional("EMBEDDING_DIMENSION") or "1024")
    )

    # Ingestion limits & concurrency
    # Max PDF upload size in megabytes; enforced while streaming to disk so an
    # oversize file is rejected without being fully buffered.
    max_upload_size_mb: int = field(
        default_factory=lambda: _env_optional_int("MAX_UPLOAD_SIZE_MB") or 50
    )
    # Max page count accepted, checked after the PDF is opened with PyMuPDF.
    max_pdf_pages: int = field(
        default_factory=lambda: _env_optional_int("MAX_PDF_PAGES") or 300
    )
    # Number of concurrent Gemini vision page-extraction calls per document
    # (bounded by an asyncio.Semaphore in the ingestion pipeline).
    ingestion_concurrency: int = field(
        default_factory=lambda: _env_optional_int("INGESTION_CONCURRENCY") or 4
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


def get_async_database_url(database_url: str) -> str:
    if database_url.startswith("postgresql+psycopg2"):
        return database_url.replace("psycopg2", "asyncpg", 1)
    return database_url
