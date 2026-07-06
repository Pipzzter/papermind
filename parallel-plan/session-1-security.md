# Session 1 — Backend Security & Hardening

You are working on **PaperMind**, a RAG-based study assistant at `C:\Users\pipoj\PycharmProjects\papermind`. Work **autonomously to completion**: do not ask the user questions; make reasonable decisions and list them in your final report. Use absolute Windows paths for all file operations.

## Context

- **Backend** (`backend/`): FastAPI + async SQLAlchemy (asyncpg/Postgres) + pgvector. Gemini via per-user Fernet-encrypted API keys (`app/core/security.py`). OAuth2 password flow + HS256 JWT (`app/api/deps.py`). Access rules centralized in `app/services/access.py` (a resource is accessible if global OR owned OR user is a subject member). Routers under `app/api/v1/routers/`: auth, user, subjects, documents, chat, folders, health. Alembic head at branch time: `c3d8e1f29a47`.
- **Frontend**: Vue 3 + Pinia (you will NOT touch it).
- Session 0 already ran: deps pinned, tests run against real Postgres (read `parallel-plan/TESTING.md` for venv + test setup), CI exists, config's Redis/SMTP settings are now optional.
- Two sibling sessions run in parallel on other branches: Session 2 owns the chat domain (`routers/chat.py`, `services/agents/**`) including the conversation IDOR fixes — those are NOT yours. Session 3 owns ingestion (`services/ingestion/**` and the **upload/status** endpoints in `routers/documents.py`) including upload filename/path-traversal/size validation — also NOT yours.

## Setup (do this first)

```powershell
git -C C:\Users\pipoj\PycharmProjects\papermind worktree add C:\Users\pipoj\PycharmProjects\papermind-wt-security -b feat/security-hardening main
```

Work exclusively in `C:\Users\pipoj\PycharmProjects\papermind-wt-security`. Create a venv there and set up tests per `parallel-plan/TESTING.md`.

## File ownership

**You own:** `backend/app/main.py`, `backend/app/middleware/`, `backend/app/core/`, `backend/app/api/deps.py`, `backend/app/services/access.py`, `backend/app/services/auth.py`, routers `auth.py`, `user.py`, `subjects.py`, `folders.py`, `health.py`, the **file-serving and delete** endpoints in `documents.py`, `app/models/user.py` + `app/models/subject.py`, schemas `user.py`/`subject.py`, one new alembic migration, `backend/.env.example`, `README.md` (env table only), `backend/tests/**`.

**You must NOT touch:** `routers/chat.py`, `app/services/agents/**`, `schemas/chat.py` (Session 2 owns), `app/services/ingestion/**`, the **upload endpoint body** in `documents.py`, `models/document.py`, `schemas/document.py` (Session 3 owns), anything under `frontend/` (Session 5 handles UI-side polish).

## The vulnerabilities (verified findings — fix all)

### 1. Unauthenticated PDF exposure (critical)
`backend/app/main.py:29-33` mounts `StaticFiles` at `/static/uploads` over the same directory uploads are written into (`documents.py:35`). Anyone can fetch `/static/uploads/{subject_id}/{filename}` with zero auth, bypassing `require_document_access` entirely.
**Fix:** remove the uploads StaticFiles mount. Authenticated serving already exists (`documents.py` has serve-PDF and serve-page-PNG endpoints guarded by `require_document_access` — verify they cover all needs and keep them). Grep the frontend read-only to confirm nothing fetches `/static/uploads/...` directly (the API client uses the authenticated endpoints — verify, and if anything does use the static path, note it in your report for Session 5).

### 2. CORS misconfiguration
`backend/app/middleware/__init__.py` sets `allow_origins=["*"]` with `allow_credentials=True`.
**Fix:** add `CORS_ORIGINS` (list) to `app/core/config.py` + `.env.example` (default `["http://localhost:5173"]`, document the production shape), and use it. Keep credentials support.

### 3. Global-flag privilege escalation → admin role
Any user can set `is_global=True` on subject create/PATCH (`subjects.py:181,224`) and on upload (`documents.py:82`), making content world-readable and polluting the public catalog.
**Fix:**
- Add `is_admin: bool` (server_default false) to `User` + **one alembic migration** (see migration rule below).
- Admin bootstrap: new optional setting `ADMIN_EMAILS` (comma-separated). On register, matching emails get `is_admin=True`; also apply at login-time check so pre-existing users get promoted. Document in `.env.example`.
- Enforce: only admins may set/change `is_global` on subjects (create + PATCH). For the upload endpoint (Session 3's function body), do NOT edit it — instead enforce centrally: add a helper in `app/services/access.py` like `ensure_can_set_global(user, is_global)` that raises 403 for non-admins, and note in your final report that Session 6 must verify the upload path calls it (Session 3 is told to use `access.py` helpers for authorization).
- Add `is_admin` to the `/users/me` response schema (`schemas/user.py`) so the frontend can adapt later.

### 4. User enumeration / PII leak
`GET /users/` (`user.py:64-71`) returns every user's email to any logged-in user.
**Fix:** restrict to admins (403 otherwise). The frontend never calls it (verified `usersApi.list` is unused), so nothing breaks.

### 5. Password policy + brute force
- `UserCreate` allows `min_length=1` passwords (`schemas/user.py`). **Fix:** min 8 chars; add a max (e.g. 128).
- No rate limiting anywhere; `/auth/token` is brute-forceable. **Fix:** wire up `slowapi` (already pinned in requirements): create the `Limiter` in a small module you own (e.g. `app/core/ratelimit.py`), register handler/middleware in `main.py`, and apply strict limits on `/auth/token` and `/auth/register` (e.g. `10/minute` and `5/minute` per IP) plus a lenient app-wide default. Export the limiter so Session 2/4 can decorate LLM endpoints later — mention this in your report.

### 6. Single-secret crypto
`app/core/security.py:24` derives the Fernet key (encrypting stored Gemini API keys) from the same `SECRET_KEY` that signs JWTs.
**Fix:** new required setting `ENCRYPTION_KEY` (separate from `SECRET_KEY`). Generation instructions in `.env.example` (e.g. `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`). Fallback for dev: if unset, derive from `SECRET_KEY` as today but log a loud warning. Note in the report: existing stored keys become undecryptable when the key changes — acceptable at this stage; handle decryption failure gracefully (treat as "no key set" rather than 500).

### 7. Missing subject deletion (needed by Session 5's UI)
There is no `DELETE /subjects/{id}`. **Add it**: owner or admin only; must cascade-delete folders, documents, chunks, conversations (check FK cascade rules in the models — add `ondelete` behavior only if already present; otherwise delete explicitly in the service) AND remove the subject's upload directory files from disk. Return 204.

### 8. Performance hardening
`subjects.py:90-116` (`list_subjects`) loads ALL subjects, filters in Python, and awaits a per-row `_member_count` (N+1 + full-table scan). **Fix:** proper SQL — filter in the query (owned OR member OR global as needed per endpoint) and compute member counts with a single grouped subquery/join.

### 9. Health endpoint
`health.py` returns static OK. Add a DB connectivity check (simple `SELECT 1`) with a degraded status payload if it fails.

### 10. Gemini key handling polish
`PUT /users/me/gemini-key` (`user.py:~38`) stores any string. Validate it cheaply on save: make one minimal Gemini API call (e.g. list models / count tokens) using the provided key; reject with 422 and a clear message if it fails. Timeout ~5s. (The `google-genai` client is already a dependency — use it directly here, do not import from `services/agents/`, which Session 2 owns.)

## Migration rule

Exactly **one** new alembic migration (the `is_admin` column). Set `down_revision = "c3d8e1f29a47"`. Name it descriptively (`add_user_is_admin`). At merge time the chain gets re-ordered across sessions — that is handled by the plan, not you. Verify `alembic upgrade head` works on a fresh scratch database in YOUR worktree.

## Testing requirements

Extend `backend/tests/` (infra from Session 0 — real Postgres, see `parallel-plan/TESTING.md`):
- **Access-control matrix for `services/access.py`**: owner / member / non-member / global-resource / admin across subjects, documents, folders — assert allowed vs 403/404 for each.
- Static uploads mount is gone: request a `/static/uploads/...` path unauthenticated → 404; authenticated serve endpoint with proper access → 200; without access → 403/404.
- `is_global` restricted to admins on subject create/PATCH; `GET /users/` admin-only; password < 8 chars → 422; register/token rate limits (can be a unit test on the limiter config if timing-based tests are flaky); duplicate-email register → 409; `DELETE /subjects/{id}` cascades and removes files (use tmp upload dir in tests).
- Fernet round-trip with `ENCRYPTION_KEY` set and unset (fallback path).

All existing tests plus yours must pass: `pytest` green before you finish.

## Definition of done

- All 10 items implemented; `.env.example` + README env table updated (`CORS_ORIGINS`, `ADMIN_EMAILS`, `ENCRYPTION_KEY`).
- `pytest` green in your worktree; app boots (`uvicorn app.main:app` smoke, Ctrl+C) with the new config.
- Work committed to `feat/security-hardening` in logical commits. Do not merge to `main`; do not push to any remote.

## Final report

List: each vulnerability → fix + file(s), new env vars, the migration filename, test coverage added, decisions made, and any cross-session notes (especially the `ensure_can_set_global` helper Session 3/6 must wire into upload, and the exported rate limiter for Sessions 2/4).