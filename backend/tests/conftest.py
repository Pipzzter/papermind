"""Test configuration and fixtures.

Tests run against a **real PostgreSQL server with the pgvector extension**,
because the ORM models use Postgres-only column types (``Vector``, ``TSVECTOR``,
``JSONB``) that cannot be created on SQLite. The suite provisions its own
**uniquely named database** (``papermind_test_<random8>``) on the target server,
enables the ``vector`` extension, creates the schema via
``Base.metadata.create_all``, and drops the database on teardown. Unique names
let several worktrees run the suite concurrently against one shared server
without clobbering each other.

Connection:
- Override with ``TEST_DATABASE_URL`` (a server URL *without* a database name,
  e.g. ``postgresql+asyncpg://postgres:postgres@localhost:5432``).
- Defaults to ``postgresql+asyncpg://postgres:postgres@localhost:5432``.

If the server is unreachable the DB-backed fixtures **skip** (they do not error),
so a machine without Postgres still gets a green — if reduced — run.

Provisioning (CREATE/DROP DATABASE, schema) runs in a synchronous session-scoped
fixture via ``asyncio.run`` so it stays independent of pytest-asyncio's per-test
event-loop management. Each async test then builds its own engine on its own
loop, which sidesteps cross-event-loop errors entirely.
"""

import asyncio
import os
import secrets

# Required settings must exist before any ``app.*`` module is imported, because
# ``app.core.config`` builds a frozen Settings object at import time and
# ``app.db.session`` eagerly constructs an engine. Provide test-safe defaults so
# the suite does not depend on a developer's local ``.env`` (and works in CI).
_TEST_ENV_DEFAULTS = {
    "APP_NAME": "PaperMind-Test",
    "ENVIRONMENT": "test",
    "API_V1_PREFIX": "/api/v1",
    "DATABASE_URL": "postgresql+asyncpg://postgres:postgres@localhost:5432/papermind_db",
    "POSTGRES_SERVER": "localhost",
    "POSTGRES_PORT": "5432",
    "POSTGRES_DB": "papermind_db",
    "POSTGRES_USER": "postgres",
    "POSTGRES_PASSWORD": "postgres",
    "SECRET_KEY": "test-secret-key-not-for-production",
    "ACCESS_TOKEN_EXPIRE_MINUTES": "30",
    "JWT_ALGORITHM": "HS256",
    "LOG_LEVEL": "WARNING",
}
for _key, _value in _TEST_ENV_DEFAULTS.items():
    os.environ.setdefault(_key, _value)

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.exc import SQLAlchemyError  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

# Import every model module so ``Base.metadata`` is fully populated before
# ``create_all`` runs. ``app.models`` re-exports them all.
import app.models  # noqa: E402,F401
from app.db.base import Base  # noqa: E402
from app.db.session import get_session  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402
from app.models.user import User as UserModel  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

# Server URL WITHOUT a trailing database name. We connect to the maintenance
# ``postgres`` database to CREATE/DROP the per-session test database.
_RAW_SERVER_URL = os.getenv(
    "TEST_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432"
).rstrip("/")

# Accept both a bare server URL and one that includes a trailing "/<dbname>".
if _RAW_SERVER_URL.count("/") > 2:
    TEST_SERVER_URL = _RAW_SERVER_URL.rsplit("/", 1)[0]
else:
    TEST_SERVER_URL = _RAW_SERVER_URL

_TEST_DB_NAME = f"papermind_test_{secrets.token_hex(4)}"


def _server_dsn(database: str) -> str:
    return f"{TEST_SERVER_URL}/{database}"


async def _provision() -> None:
    """Create the unique test DB, enable pgvector, and build the schema."""
    admin = create_async_engine(_server_dsn("postgres"), isolation_level="AUTOCOMMIT")
    try:
        async with admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{_TEST_DB_NAME}"'))
    finally:
        await admin.dispose()

    engine = create_async_engine(_server_dsn(_TEST_DB_NAME))
    try:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await conn.run_sync(Base.metadata.create_all)
    finally:
        await engine.dispose()


async def _teardown() -> None:
    """Drop the unique test database, terminating any lingering backends."""
    admin = create_async_engine(_server_dsn("postgres"), isolation_level="AUTOCOMMIT")
    try:
        async with admin.connect() as conn:
            await conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :name AND pid <> pg_backend_pid()"
                ),
                {"name": _TEST_DB_NAME},
            )
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{_TEST_DB_NAME}"'))
    finally:
        await admin.dispose()


async def _reachable() -> bool:
    engine = create_async_engine(_server_dsn("postgres"), isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except (SQLAlchemyError, OSError, ConnectionError):
        return False
    finally:
        await engine.dispose()


@pytest.fixture(scope="session")
def test_database():
    """Session-scoped: provision the unique pgvector test DB (or skip).

    Synchronous on purpose — it drives its own event loop via ``asyncio.run`` so
    provisioning is independent of pytest-asyncio's per-test loop handling.
    """
    if not asyncio.run(_reachable()):
        pytest.skip(
            "PostgreSQL is not reachable at "
            f"{TEST_SERVER_URL!r}. Start it (e.g. "
            "`docker compose -f docker/docker-compose.yml up -d papermind-db`) "
            "or set TEST_DATABASE_URL. Skipping DB-backed tests."
        )
    asyncio.run(_provision())
    try:
        yield _server_dsn(_TEST_DB_NAME)
    finally:
        asyncio.run(_teardown())


@pytest_asyncio.fixture()
async def db_engine(test_database):
    """Function-scoped async engine bound to the provisioned test DB."""
    engine = create_async_engine(test_database, future=True)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture()
async def db_session(db_engine):
    """A session bound to the test DB; truncates all tables after each test."""
    async_session = async_sessionmaker(
        db_engine, expire_on_commit=False, class_=AsyncSession
    )
    async with async_session() as session:
        yield session
        await _truncate_all_tables(session)


async def _truncate_all_tables(session: AsyncSession) -> None:
    # TRUNCATE ... RESTART IDENTITY CASCADE resets sequences and clears
    # dependent rows, keeping tests isolated and ID-stable.
    table_names = ", ".join(
        f'"{t.name}"' for t in reversed(Base.metadata.sorted_tables)
    )
    if table_names:
        await session.execute(text(f"TRUNCATE {table_names} RESTART IDENTITY CASCADE"))
        await session.commit()


@pytest_asyncio.fixture()
async def api_client(db_session):
    """HTTPX client bound to the ASGI app, with ``get_session`` overridden to
    reuse the test session so route handlers hit the test database."""

    async def override_get_session():
        yield db_session

    fastapi_app.dependency_overrides[get_session] = override_get_session
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    fastapi_app.dependency_overrides.pop(get_session, None)


@pytest.fixture(autouse=True)
def _disable_rate_limiting():
    """Disable slowapi rate limiting for the whole suite.

    The shared ``Limiter`` keeps per-IP counters in process memory, so the many
    ``/auth/register`` and ``/auth/token`` calls across tests would otherwise
    trip the strict per-IP limits and cause spurious 429s (and order-dependent
    flakiness). Rate-limit *behavior* is covered directly in
    ``tests/core/test_ratelimit.py`` with the limiter explicitly enabled.
    """
    from app.core.ratelimit import limiter

    previous = limiter.enabled
    limiter.enabled = False
    try:
        yield
    finally:
        limiter.enabled = previous


@pytest.fixture(autouse=True)
def _stub_ai_key_validation(monkeypatch):
    """Never call a real provider API when a user saves an API key in tests.

    Saving a key live-validates it against the provider (a real Gemini/OpenAI
    call). Tests set dummy keys, so stub the validation to a no-op suite-wide;
    tests asserting the rejection path re-patch it locally.

    Patched on the *router module*, not the orchestrator, because the router
    imported the name at module load — rebinding it at the source would not
    affect the already-bound reference.
    """
    from app.api.v1.routers import user as user_router

    async def _accept_any_key(provider, api_key):
        return None

    monkeypatch.setattr(user_router, "validate_key", _accept_any_key)


@pytest.fixture()
def mock_user_repository():
    """A fully mocked ``AsyncSession`` for service-layer unit tests (no DB)."""
    from unittest.mock import AsyncMock, Mock

    session = AsyncMock(spec=AsyncSession)
    session.add = Mock()
    session.commit = AsyncMock()
    session.refresh = AsyncMock()
    session.rollback = AsyncMock()
    session.execute = AsyncMock()
    return session


@pytest.fixture()
def user_factory():
    """Build a detached ``User`` model instance for unit tests."""

    def _factory(
        *,
        user_id: int = 1,
        email: str = "demo@example.com",
        full_name: str | None = "Demo",
        hashed_password: str = "hashed",
    ):
        user = UserModel(
            email=email, hashed_password=hashed_password, full_name=full_name
        )
        user.id = user_id
        return user

    return _factory
