# Session 0 — Foundations & shared primitives

You are working on **PaperMind** (RAG study assistant → collaborative student knowledge platform)
at `C:\Users\pipoj\PycharmProjects\papermind`. Work **autonomously to completion**: no questions;
make reasonable decisions inside `parallel-plan-v2/DECISIONS.md` and list them in your final report.
Use absolute Windows paths for every file operation. Backend is FastAPI + async SQLAlchemy +
Postgres/pgvector; frontend is Vue 3 + Vite + Pinia + Tailwind v4 (dark "Scholarly Aurora" theme).

**Read first:** `parallel-plan-v2/DECISIONS.md`, `parallel-plan-v2/CONTRACTS.md`,
`parallel-plan/TESTING.md` (backend test infra). You run **alone, directly on `main`** — no
worktree. Everything downstream branches from your work, so keep it correct and green.

## What already exists (verified — trust these)
- Head Alembic revision is `e5b9c3f1a8d2` (`backend/alembic/versions/e5b9c3f1a8d2_add_study_tools.py`);
  chain: `0e8f9682ceca → b7f3a2c9d1e4 → c3d8e1f29a47 → d4a1b2c3e5f7 → d4a1b7c2e9f0 → e5b9c3f1a8d2`.
- User model `backend/app/models/user.py`: `id, email(unique,NOT NULL), hashed_password(NOT NULL,
  line 13), full_name, gemini_api_key_encrypted, is_admin(19-21), reset_token_*, created_at,
  updated_at`; helper `set_password()` (40-41). NO google_id/avatar_url.
- Document model `backend/app/models/document.py`: `status` (line 60), `page_count`(69),
  `pages_processed`(71), `total_pages`(42), `is_global`(49), `error_message`(75), `ingested_at`(77),
  `filename`, `file_path`. NO file_type column. `IngestionStatus` constants block at lines 9-26.
- `ensure_can_set_global` (`backend/app/services/access.py:249-264`) raises 403 for non-admin when
  `is_global=True`. Callers: `subjects.py:213` (create), `subjects.py:279-285` (update),
  `documents.py:177` (upload).
- Config `backend/app/core/config.py`: frozen `Settings` dataclass (64-167), env helpers
  `_env_required/_env_optional/_env_optional_int/_env_csv` (12-52), `@lru_cache get_settings()`
  (170-172). **Working tree has uncommitted WIP** swapping the embedder from local
  sentence-transformers to Gemini API (`embedder.py`, `pipeline.py`, `retriever.py`, `agent.py`,
  `config.py`, `.env.example`, `Dockerfile`, `requirements.txt`, `tests/services/
  test_ingestion_pipeline.py`, new `tests/services/test_embedder.py`). This WIP is intended — commit
  it.
- Frontend: `AppHeader.vue` user menu at lines 116-176 (avatar button 118-127 shows `userInitial`,
  dropdown 137-174 with "Profile & settings" + "Log out"); `userInitial` util at
  `frontend/src/utils/userInitial.ts`. `FormField.vue` (86 ln) has a password reveal toggle already
  but NO error prop. Modal base `components/ui/AppModal.vue` (focus trap/Esc/backdrop). `App.vue`
  wraps `<DefaultLayout><RouterView/></DefaultLayout>`. Router `frontend/src/router/index.ts`
  (guard 78-95, catch-all not-found 61-68). `main.ts` mounts after `auth.bootstrap()` (37-39) and
  wires the 401 handler (21-33). NO toast system anywhere; feedback is inline `AlertBanner` only.
  HTTP client `frontend/src/api/client.ts` uses plain `fetch`, no timeouts.

## File ownership (you may edit)
Backend: `backend/app/models/user.py`, `backend/app/models/document.py`,
`backend/app/services/access.py` (only `ensure_can_set_global`), `backend/app/core/config.py`
(only if a settings tweak is needed for the commit), `backend/alembic/versions/**` (your ONE new
migration), plus the already-modified WIP files (commit as-is; only fix if `pytest` fails).
Frontend: `frontend/src/components/ui/UserAvatar.vue` (new), `frontend/src/components/ui/
ToastHost.vue` (new), `frontend/src/composables/useToast.ts` (new), `frontend/src/components/
layout/UserMenu.vue` (new), `frontend/src/components/layout/AppHeader.vue` (extract menu),
`frontend/src/components/ui/FormField.vue` (add error prop), `frontend/src/App.vue` (mount
ToastHost + error boundary), `frontend/src/main.ts` (bootstrap timeout), `frontend/src/api/
client.ts` (fetch timeout), `frontend/src/router/index.ts` (page titles), `frontend/src/types/
index.ts` (add `User.avatar_url`), `frontend/src/pages/ProfilePage.vue` (use UserAvatar),
`frontend/src/utils/userInitial.ts` (unchanged, just referenced). Commit the `parallel-plan-v2/`
folder too.

**Do NOT** touch chat/library/study pages, upload flow, or add features beyond this list — later
sessions own those.

## Tasks

### 1. Commit the pending embedder WIP
Review `git status` / `git diff`. The WIP replaces the local embedder with a Gemini-API embedder.
Run `pytest` (per `parallel-plan/TESTING.md`; skips gracefully if Postgres is unreachable — start
the DB via `docker compose -f docker/docker-compose.yml up -d db` if you can). If green (or only
env-skipped), commit it as `chore(ingestion): switch to Gemini API embedder (commit WIP)`. If a
test genuinely fails because of the WIP, fix minimally, then commit. Then commit the
`parallel-plan-v2/` planning folder separately (`docs: add v2 overhaul plan`).

### 2. The single Alembic migration (CONTRACTS C1)
Create ONE revision `down_revision = "e5b9c3f1a8d2"`, message `add identity + document file_type`:
- `users.google_id VARCHAR(255) NULL` + unique index `ix_users_google_id`.
- `users.avatar_url VARCHAR(1024) NULL`.
- `users.hashed_password` → `nullable=True` (`op.alter_column`). Downgrade restores NOT NULL.
- `documents.file_type VARCHAR(20) NOT NULL server_default 'pdf'`.
Update the models to match: `user.py` (add `google_id`, `avatar_url`; `hashed_password` →
`nullable=True`), `document.py` (add `file_type` + a `FileType` constants block:
`PDF="pdf" MARKDOWN="markdown" TEXT="text" IMAGE="image"`, and an `ALLOWED` frozenset). Verify
`alembic upgrade head` on a fresh DB and `alembic heads` shows exactly one head. Confirm tests'
`Base.metadata.create_all` picks up the new columns (run the doc/user tests).

### 3. Open publishing to all users (DECISIONS D2, CONTRACTS C4)
Change `ensure_can_set_global` (`access.py:249`) so it no longer requires admin — any user may set
global. Keep the function signature; simplest is to make it a no-op (or validate nothing) since
callers already enforce ownership/upload access. Update `backend/tests/services/test_access.py` and
any subject/document tests that assert the old 403 (search for `Only administrators can publish`).
Add/adjust a test proving a non-admin owner CAN now publish their own subject.

### 4. Frontend shared primitives (CONTRACTS C7) — the reusable foundation
- **`UserAvatar.vue`**: props `{ user, size }`; `<img>` when `user.avatar_url`, else the gradient
  initial circle (reuse `userInitial`). Sizes sm/md/lg. Descriptive `alt`.
- **Toast system**: `useToast.ts` (module-level reactive queue or tiny Pinia store) with
  `success/error/info(msg)`, auto-dismiss ~4s + manual close; `ToastHost.vue` (stacked, top-right or
  bottom-right, `aria-live="polite"`, animated, on the aurora theme). Mount `<ToastHost>` once in
  `App.vue`.
- **`UserMenu.vue`**: extract the avatar+dropdown out of `AppHeader.vue` (lines 116-176) into this
  component, swapping the initial-only button for `<UserAvatar>`. Add Esc-to-close and focus
  management (the current dropdown only closes on outside click). `AppHeader` renders `<UserMenu>`.
- **`FormField.vue`**: add optional `error?: string`; when present set `aria-invalid`,
  `aria-describedby`, and error styling + message `<p>`; also wire `hint` via `aria-describedby`.
  Keep 100% backward compatible.
- **`User.avatar_url`**: add to `frontend/src/types/index.ts` `User`; update `ProfilePage.vue`
  account section (122-133) to render `<UserAvatar size="lg">`.
- **Per-route page titles**: add `meta.title` to every route in `router/index.ts` and a single
  `router.afterEach` setting `document.title = \`${to.meta.title ?? 'PaperMind'} · PaperMind\``
  (avoid double "PaperMind" — pick a clean format).

### 5. Global resilience (audit findings)
- **Fetch timeout** in `client.ts`: wrap `fetch` calls with an `AbortController` + timeout
  (~30s default, longer/none for uploads and SSE which manage their own lifetimes). On timeout throw
  an `ApiError` with a friendly message. Don't break the existing `signal` passthrough for SSE.
- **Bootstrap timeout** in `main.ts`: don't let a hung backend block mount forever — race
  `auth.bootstrap()` against a timeout and mount regardless (the app already tolerates
  `sessionUnreachable`).
- **App-level error boundary**: add `app.config.errorHandler` (log + a toast) and an
  `onErrorCaptured`/fallback in `App.vue` so an unexpected render error shows a themed fallback
  instead of a white screen.

## Verification (mandatory)
- Backend: `pytest` green (or only env-skipped) — especially access, user, and document tests, and
  `alembic upgrade head` on a fresh DB with a single head.
- Frontend: `npm run build` (type-check + build) green; `npm run test:unit` green; add focused
  Vitest for `UserAvatar` (img vs initial) and `useToast` (enqueue/dismiss). If you changed
  `FormField`, ensure its usage still type-checks.
- Sanity-run the app if feasible (db + uvicorn + `npm run dev`): header shows the avatar/menu, a
  toast can fire, page titles change per route.

## Definition of done
WIP committed; single migration in place and upgrading cleanly; publishing open to all users with
tests updated; all C7 primitives built, consumed where noted, and unit-tested; resilience changes
in; `pytest` + `npm run build` + `npm run test:unit` green. Commit to `main` in logical increments.

## Final report
List: the migration revision id (downstream needs it), every new/changed file, the exact new
`useToast`/`UserAvatar`/`UserMenu` APIs (so Wave 1 consumes them correctly), any deviation from
CONTRACTS (update CONTRACTS.md if so), and anything downstream sessions must know.
