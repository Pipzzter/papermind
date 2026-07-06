# Session 0 — Foundations & Baseline

You are working on **PaperMind**, a RAG-based study assistant at `C:\Users\pipoj\PycharmProjects\papermind`. Work **autonomously to completion**: do not ask the user questions; make reasonable decisions and list them in your final report. Use absolute Windows paths for all file operations.

## Context

- **Backend** (`backend/`): FastAPI + async SQLAlchemy (asyncpg/Postgres) + pgvector hybrid search (vector HNSW + tsvector, RRF fusion in `app/services/agents/rag_chat/retriever.py`). Gemini (`google-genai`) for vision chunking and chat, per-user Fernet-encrypted API keys. OAuth2 password flow + HS256 JWT. Alembic migrations (head: `c3d8e1f29a47`). Entry: `backend/app/main.py`, prefix `/api/v1`, routers: auth, user, subjects, documents, chat, folders, health.
- **Frontend** (`frontend/`): Vue 3 + Vite 6 + TS + Pinia + Tailwind v4. Pages: Home, Library, Chat, Login, Register, Profile.
- **Docker**: `docker/docker-compose.yml` (backend, frontend, `ankane/pgvector` db with healthcheck).
- There are **~7,200 lines of uncommitted work** (37 modified files, 1 deleted migration, ~28 untracked files) — an entire feature drop: auth UI, folders, subject membership/ACL, Pinia stores, 4 new pages.

## Your mission

Make the repo a clean, reproducible, tested base so that 5 parallel sessions can branch from `main` safely. You work **directly on `main`** (no worktree). This session MUST run alone — nothing else touches the repo while you work.

## Tasks

### 1. Git hygiene, then commit the WIP
1. Create `.gitattributes` at repo root: `* text=auto`, explicit `eol=lf` for `*.py *.ts *.vue *.css *.md *.yml *.yaml *.json *.toml *.ini`, and binary markers for `*.png *.pdf *.ico`. This stops the pervasive CRLF warnings.
2. Add `backend/app/static/uploads/` to `.gitignore` (uploaded PDFs must never be committed). Verify `.env` files are already ignored (they are — confirm).
3. Review `git status` and `git diff --stat`. Commit ALL pending work in logical commits (suggested split: one for backend auth/membership/folders/ACL, one for frontend pages/components/stores, one for `parallel-plan/` docs, one chore for gitattributes/gitignore). Do NOT use `git add -A` blindly — add paths explicitly. Nothing dangerous is pending (verified: no .env, binaries, or IDE files), but re-verify before staging.

### 2. Dependency pinning & cleanup
- Root `requirements.txt` is fully unpinned. Create a venv at `backend\.venv` (try `py -3.13`, fall back to the available Python 3.12 — if 3.12 is used, note it in the report and update README's stated requirement), install everything, then pin exact versions (`pip freeze` cross-referenced against requirements.txt — keep only direct deps pinned, don't dump the whole freeze).
- Move test/dev-only packages (`pytest`, `pytest-asyncio`) into `requirements-dev.txt`.
- **Remove** confirmed-dead deps: `databases`, `celery`, `flower`, `fastapi-pagination`, `loguru` (grep `backend/app/` first to confirm zero imports of each before removing).
- **KEEP** even though currently unused: `slowapi` (Session 1 will use it), `tenacity` (Session 3 will use it), `aiosqlite` (test fixtures), `redis` — actually remove `redis` too if nothing imports it and you also complete Task 3 below.
- Resolve the redundant auth stacks: both `python-jose` and `pwdlib` are present. Check which is actually imported (`backend/app/core/security.py`, `backend/app/api/deps.py`, `backend/app/services/auth.py`) and remove the unused one.
- Frontend: move `@types/markdown-it` from `dependencies` to `devDependencies` in `frontend/package.json`; run `npm install` to update the lockfile.

### 3. Config: stop requiring dead settings
`backend/app/core/config.py` requires `REDIS_URL` (line ~49) and SMTP settings (lines ~55-61) that nothing uses. Make them `Optional` with `None` defaults (they stay documented in `.env.example` as optional). The app must boot with only genuinely needed vars. Keep the fail-fast behavior for the real requirements (DATABASE_URL parts, SECRET_KEY, GEMINI key handling). Update `backend/.env.example` comments accordingly and the README env table.

### 4. Repair the test infrastructure (critical deliverable)
Current state: `backend/tests/` (8 files: auth/user/health routers + services + schema, `pytest.ini`, conftest with in-memory SQLite + httpx ASGITransport). Problem: models use Postgres-only types (`Vector`, `TSVECTOR`, `JSONB`) so `Base.metadata.create_all` on SQLite likely fails, and the tests predate heavy router changes.

Fix it properly — **tests must run against real Postgres (pgvector)**:
1. Rework `backend/tests/conftest.py`: connect to a Postgres server (default `postgresql+asyncpg://postgres:postgres@localhost:5432`, overridable via `TEST_DATABASE_URL` env var). Each test session creates a **uniquely named database** (e.g. `papermind_test_<random8>`), runs `CREATE EXTENSION IF NOT EXISTS vector`, creates tables via `Base.metadata.create_all`, and drops the database on teardown. Unique names make parallel test runs from multiple worktrees safe against one shared Postgres.
2. Check `docker/docker-compose.yml`: if the `db` service doesn't publish `5432` to the host, add the port mapping so local tests can reach it.
3. If Postgres is unreachable, tests must **skip with a clear message** (pytest fixture-level skip), not error.
4. Fix the existing auth/user/health tests so they pass against the current (heavily modified) routers. Delete assertions that are simply stale; keep coverage equivalent.
5. Run the suite: start the db (`docker compose -f docker/docker-compose.yml up -d db`) and get `pytest` green.

### 5. Write `parallel-plan/TESTING.md`
A short doc for the other sessions (they run in separate worktrees): how to create their venv, install deps, ensure the shared db container is up, and run `pytest` (mention the unique-test-db isolation and `TEST_DATABASE_URL`). Include frontend commands (`npm ci`, `npm run build`, `npm run type-check` — check the actual script names in `frontend/package.json`).

### 6. CI — GitHub Actions
Create `.github/workflows/ci.yml`:
- **backend job**: Python (matching the venv version), services: `ankane/pgvector` with health check, install `requirements-dev.txt`, run `ruff check` (a `.pre-commit-config.yaml` exists — mirror its ruff config) and `pytest` with `TEST_DATABASE_URL` pointing at the service.
- **frontend job**: Node LTS, `npm ci`, type-check, `npm run build`.
- Trigger on push + PR to `main`.

### 7. Small correctness fixes (quick wins other sessions build on)
1. **tsquery crash**: `backend/app/services/agents/rag_chat/retriever.py:152` builds `" & ".join(query.split())` into `to_tsquery` — punctuation (`'`, `(`, `!`, `:`) causes a Postgres syntax error → 500 on chat. Replace with `websearch_to_tsquery` (or `plainto_tsquery`) using the **same text-search config** the ingestion pipeline uses for the indexed tsvector (check `backend/app/services/ingestion/pipeline.py` — must match or recall breaks).
2. **Register status code**: backend raises 400 "Email already registered" (`backend/app/services/auth.py:~37`) but `frontend/src/pages/RegisterPage.vue:36` branches on **409**. Change backend to 409 (`HTTP_409_CONFLICT`). Also wrap the check-then-insert race: catch `IntegrityError` on the unique email constraint → same 409 (no 500s).
3. **Subject slug race**: `backend/app/api/v1/routers/subjects.py:~169-175` check-then-insert → catch `IntegrityError` → 409.
4. **Vite proxy**: `frontend/vite.config.ts:27-32` proxies `/api` to `http://papermind-backend:8000` (Docker-only hostname) and hardcodes an ngrok host (line ~26). Make the proxy target `process.env.VITE_PROXY_TARGET ?? 'http://localhost:8000'` and remove the ngrok host (or read from env). Keep Docker working: set `VITE_PROXY_TARGET=http://papermind-backend:8000` in the frontend Docker setup (check `docker/frontend/Dockerfile` / compose for where env goes).
5. `frontend/index.html:2`: `<html lang="">` → `lang="en"`.
6. Delete dead code: `backend/app/services/agents/base.py` (unused `BaseAgent` ABC left over from the repo's AdForge past — verify nothing imports it) and `backend/app/dependencies.py` (redundant `get_cached_settings`, unused — verify, then delete and fix any imports).

### 8. Final verification & commit
- `pytest` green (against dockerized pg), `npm run build` + type-check green.
- Fresh-DB migration check: create a scratch database, run `alembic upgrade head` (chain `0e8f9682ceca` → `b7f3a2c9d1e4` → `c3d8e1f29a47`) — must succeed.
- Commit remaining work in logical commits. Leave `main` clean (`git status` empty).

## Do NOT

- Do not fix the security issues (unauth static files, IDOR, CORS, path traversal) — Session 1/2/3 own those.
- Do not touch chat streaming, ingestion pipeline structure, or any feature work.
- Do not create new alembic migrations.
- Do not push to any remote.

## Final report

List: commits created, deps removed/pinned (with versions), Python version used, test suite status (pass/skip counts), CI file path, decisions made, and anything you found that later sessions should know (append those to `parallel-plan/TESTING.md` or note them clearly).
