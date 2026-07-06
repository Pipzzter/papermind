# TESTING — how to build, test, and run PaperMind

This is the shared setup + testing guide for every parallel session. Session 0
established this baseline; keep it green. Windows/PowerShell paths are shown, but
the commands map 1:1 to macOS/Linux.

---

## TL;DR

```powershell
# Backend
py -3.12 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install --upgrade pip wheel setuptools
backend\.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
backend\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# Start the shared pgvector DB (publishes localhost:5432)
docker compose -f docker\docker-compose.yml up -d papermind-db

# Run the backend suite (from backend/)
cd backend
$env:TEST_DATABASE_URL = "postgresql+asyncpg://postgres:postgres@localhost:5432"
..\backend\.venv\Scripts\python.exe -m pytest

# Frontend
cd frontend
npm ci
npm run type-check
npm run build
```

---

## Python version

- **Use Python 3.12** (the local baseline venv is 3.12.10). Python **3.13 is not
  installed** on the dev machine, so `py -3.13` will fail — fall back to
  `py -3.12`. The Docker image (`docker/backend/Dockerfile`) still uses
  `python:3.13-slim`; the code is compatible with both. CI pins **3.12**.
- The venv lives at `backend/.venv` (gitignored).

## Installing dependencies

- Runtime deps are pinned in `requirements.txt`; dev/test tools in
  `requirements-dev.txt` (which includes `-r requirements.txt`).
- Install **torch CPU first** from the PyTorch CPU index (same as the
  Dockerfile), then the rest:

  ```powershell
  backend\.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
  backend\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
  ```

  Note: `torch` + `sentence-transformers` are only imported **lazily** (at
  embedding time), so the app and the test suite import fine without a model
  download. They are installed to mirror production and to support any test that
  exercises real embeddings.

## The database (required for the full suite)

Tests run against **real PostgreSQL with the `pgvector` extension** — the ORM
uses Postgres-only types (`Vector`, `TSVECTOR`, `JSONB`) that cannot be created
on SQLite.

Start the shared container (it publishes `5432` to the host):

```powershell
docker compose -f docker\docker-compose.yml up -d papermind-db
docker ps   # wait until papermind-db is "healthy"
```

### Test-database isolation (important for parallel worktrees)

`backend/tests/conftest.py` provisions a **uniquely named database per run**
(`papermind_test_<random8>`), enables `vector`, creates the schema via
`Base.metadata.create_all`, and **drops it on teardown**. Because each run uses a
fresh, uniquely named DB on the shared server, **multiple worktrees can run
`pytest` concurrently** against the one `papermind-db` container without
colliding. Tables are `TRUNCATE ... RESTART IDENTITY CASCADE`-d between tests.

### `TEST_DATABASE_URL`

- Points at the **server** (no database name):
  `postgresql+asyncpg://postgres:postgres@localhost:5432`.
- Default if unset: `postgresql+asyncpg://postgres:postgres@localhost:5432`.
- A trailing `/<dbname>` is tolerated (stripped) so either form works.
- If Postgres is **unreachable**, the DB-backed tests **skip with a clear
  message** (they do not error); pure unit tests still run. So a green run with
  skips means "DB wasn't up", not "tests broken" — check the skip reason.

## Running the backend suite

```powershell
cd backend
$env:TEST_DATABASE_URL = "postgresql+asyncpg://postgres:postgres@localhost:5432"
..\backend\.venv\Scripts\python.exe -m pytest
```

- Baseline (Session 0): **30 passed** with the DB up; **22 passed / 8 skipped**
  with the DB down.
- Lint with the same check CI runs:
  ```powershell
  backend\.venv\Scripts\python.exe -m ruff check backend\app backend\tests
  ```
  Note: the repo is **not** uniformly `ruff format`-clean (pre-existing drift);
  CI runs `ruff check` only, not `ruff format --check`. Don't mass-reformat
  unrelated files. `black`/`isort`/`ruff` also run via `.pre-commit-config.yaml`.

## Frontend

Script names (from `frontend/package.json`):

```powershell
cd frontend
npm ci               # clean install from package-lock.json
npm run type-check   # vue-tsc --build
npm run build        # runs type-check + vite build (outputs to dist/, gitignored)
npm run lint         # eslint --fix (optional)
```

## Alembic migrations

Chain (head last): `0e8f9682ceca` (init) -> `b7f3a2c9d1e4` (folders) ->
`c3d8e1f29a47` (drop subjects.semester). The init migration creates the `vector`
extension itself. To verify on a fresh DB:

```powershell
# create an empty scratch DB on the running container, then:
cd backend
$env:DATABASE_URL = "postgresql+psycopg2://postgres:postgres@localhost:5432/<scratch_db>"
..\backend\.venv\Scripts\python.exe -m alembic upgrade head
```

`alembic env.py` reads `settings.database_url` (the **psycopg2** sync URL), not
`TEST_DATABASE_URL`.

## CI

`.github/workflows/ci.yml` runs on push/PR to `main`:
- **backend**: Python 3.12, `ankane/pgvector` service (health-checked), installs
  torch CPU + `requirements-dev.txt`, `ruff check`, then `pytest` with
  `TEST_DATABASE_URL` pointed at the service.
- **frontend**: Node LTS, `npm ci`, `npm run type-check`, `npm run build`.

---

## Notes for later sessions (durable — read before you start)

These are decisions/findings from Session 0 that affect everyone:

1. **Config is now fail-fast only on real requirements.** `REDIS_URL` and all
   SMTP settings (`EMAIL_FROM`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`,
   `SMTP_PASSWORD`) are **Optional** (`None` default) in
   `backend/app/core/config.py`. The app boots without them. If a session wires
   up Redis/email, add a runtime guard (`if settings.redis_url is None: ...`).

2. **Auth libraries:** BOTH `python-jose` (JWT) and `pwdlib[argon2]` (password
   hashing) are used and required — they are *not* redundant. `python-jose` is
   `app/core/security.py` JWT sign/verify; `pwdlib` is password hash/verify.
   Do not remove either.

3. **`loguru` is kept** — it is imported by `app/core/logging.py` (wired in
   `app/main.py`). Earlier plans called it dead; it is not. Removing it breaks
   startup.

4. **Removed dead deps:** `databases`, `celery`, `flower`, `fastapi-pagination`,
   `redis` (zero imports). `slowapi`, `tenacity`, `aiosqlite` are intentionally
   kept for Sessions 1/3/tests even though currently unused.

5. **Dead code deleted:** `backend/app/services/agents/base.py` (`BaseAgent`) and
   `backend/app/dependencies.py` (`get_cached_settings`). Use
   `app.core.config.get_settings` for settings.

6. **tsquery fix (Session 2/3 relevant):** `retriever.py` now uses
   `websearch_to_tsquery('simple', :query)` (was `to_tsquery` with a manually
   `&`-joined string, which 500'd on punctuation). The text-search config
   **`'simple'`** MUST match the ingestion side
   (`pipeline.py` builds `search_vector` with `to_tsvector('simple', ...)`). If
   you change one, change both or recall breaks.

7. **409 conventions:** register (`services/auth.py`) and subject-create
   (`routers/subjects.py`) now return **409** on duplicate email / slug, and both
   wrap the check-then-insert in an `IntegrityError` handler (with
   `session.rollback()`) so a race yields a clean 409 rather than a 500. Follow
   this pattern for other unique-constraint inserts.

8. **Vite proxy is env-driven:** `frontend/vite.config.ts` proxies `/api` to
   `process.env.VITE_PROXY_TARGET ?? 'http://localhost:8000'`. Docker sets
   `VITE_PROXY_TARGET=http://papermind-backend:8000` via the frontend service's
   `environment:` block in `docker/docker-compose.yml`. The hardcoded ngrok
   `allowedHosts` entry was removed.

9. **Test fixtures:** DB-backed tests use `api_client` / `db_session` (real DB).
   Pure unit tests use `mock_user_repository` / `user_factory` (no DB). The
   router-level `conftest.py` provides `mock_auth_service` / `mock_health_service`
   for mocking those routers. The old SQLite in-memory conftest is gone.

10. **Router mount points** (post-WIP, `api/v1/routers/__init__.py`): auth at
    `/auth` (no extra prefix), health at `/health`, users at `/users`, subjects
    at `/subjects`, documents + folders at the root (`""`), chat at `/chat`. The
    old `/user/` (singular) create/list endpoints are **gone**.

11. **Security issues are intentionally NOT fixed here** (unauth static file
    serving, IDOR, CORS, path traversal) — they belong to Sessions 1/2/3. See the
    per-session files.

12. **Do not commit** `backend/app/static/uploads/` (now gitignored), `.env`
    files, `backend/.venv`, or `frontend/dist`.
