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


def _env_csv(name: str) -> tuple[str, ...]:
    """Parse a comma-separated env var into a tuple of trimmed, non-empty values.

    Returns an empty tuple when the variable is unset/blank. A tuple (hashable,
    immutable) keeps the frozen ``Settings`` dataclass hashable.
    """
    raw_value = _env_optional(name)
    if raw_value is None:
        return ()
    return tuple(part.strip() for part in raw_value.split(",") if part.strip())


def _env_cors_origins(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    """Parse allowed CORS origins from a comma-separated env var.

    Accepts e.g. ``https://app.example.com,https://staging.example.com``.
    Falls back to ``default`` (the local dev frontend) when unset/blank.
    """
    parsed = _env_csv(name)
    return parsed or default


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
    # Dedicated key for encrypting secrets at rest (Fernet), kept separate from
    # the JWT-signing ``SECRET_KEY``. Optional: if unset we fall back to deriving
    # a key from ``SECRET_KEY`` (with a loud warning) so dev still works.
    encryption_key: str | None = field(
        default_factory=lambda: _env_optional("ENCRYPTION_KEY")
    )
    access_token_expire_minutes: int = field(
        default_factory=lambda: _env_required_int("ACCESS_TOKEN_EXPIRE_MINUTES")
    )
    jwt_algorithm: str = field(default_factory=lambda: _env_required("JWT_ALGORITHM"))
    # Allowed CORS origins (comma-separated in the env). Credentials are enabled,
    # so this must be an explicit allow-list — never ``*`` with credentials.
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: _env_cors_origins(
            "CORS_ORIGINS", ("http://localhost:5173",)
        )
    )
    # Emails (comma-separated) that are granted admin on register/login. Admins
    # may publish global content and list all users.
    admin_emails: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            e.lower() for e in _env_csv("ADMIN_EMAILS")
        )
    )
    # Google Identity Services client id — the OAuth 2.0 Web client id used to
    # verify "Sign in with Google" ID tokens (POST /auth/google) and rendered by
    # the frontend GIS button. Optional: when blank, /auth/google returns 503 and
    # the frontend hides the button, so the app runs with zero Google setup.
    google_client_id: str = field(
        default_factory=lambda: _env_optional("GOOGLE_CLIENT_ID") or ""
    )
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
    # Password-reset token lifetime (minutes) and the frontend base URL used to
    # build the reset link (``{frontend_base_url}/reset-password?token=...``).
    password_reset_token_ttl_minutes: int = field(
        default_factory=lambda: _env_optional_int("PASSWORD_RESET_TOKEN_TTL_MINUTES")
        or 60
    )
    frontend_base_url: str = field(
        default_factory=lambda: _env_optional("FRONTEND_BASE_URL")
        or "http://localhost:5173"
    )
    log_level: str = field(default_factory=lambda: _env_optional("LOG_LEVEL") or "INFO")

    # AI/LLM Settings
    # Two providers are supported for generation (chat, page vision, study
    # tools): Gemini and OpenAI. Per-user keys are the source of truth for those,
    # so the server-level keys below are optional convenience defaults.
    gemini_api_key: str | None = field(
        default_factory=lambda: _env_optional("GEMINI_API_KEY")
    )
    gemini_model: str = field(
        default_factory=lambda: _env_optional("GEMINI_MODEL") or "gemini-3.5-flash"
    )
    # OPENAI_API_KEY is NOT optional in the same sense: embeddings always run on
    # it (see below), so without it ingestion and vector search cannot work.
    openai_api_key: str | None = field(
        default_factory=lambda: _env_optional("OPENAI_API_KEY")
    )
    openai_model: str = field(
        default_factory=lambda: _env_optional("OPENAI_MODEL") or "gpt-5.6-terra"
    )

    # Embeddings (OpenAI, ALWAYS — regardless of which provider a user picked
    # for generation). Vectors from different models are not comparable, so the
    # whole index must come from one model; making this per-user would corrupt
    # retrieval. text-embedding-3-large is OpenAI's best embedding model and is
    # truncated via the Matryoshka `dimensions` parameter to embedding_dimension
    # (1024) so vectors fit the existing Vector(1024) chunk column and its HNSW
    # index (pgvector cannot HNSW-index the native 3072 dims).
    embedding_model: str = field(
        default_factory=lambda: _env_optional("EMBEDDING_MODEL")
        or "text-embedding-3-large"
    )
    embedding_dimension: int = field(
        default_factory=lambda: int(_env_optional("EMBEDDING_DIMENSION") or "1024")
    )
    # Re-embed chunks left without a vector (e.g. by the OpenAI embedding
    # migration) in the background at startup. Set to "false" to run the backfill
    # manually instead — see scripts/reembed.py.
    reembed_on_startup: bool = field(
        default_factory=lambda: (_env_optional("REEMBED_ON_STARTUP") or "true").lower()
        not in ("false", "0", "no")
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
