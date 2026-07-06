# Session 6 — Integration, QA & Release

You are working on **PaperMind**, a RAG-based study assistant at `C:\Users\pipoj\PycharmProjects\papermind`. Work **autonomously to completion**: do not ask the user questions; make reasonable decisions and list them in your final report. Use absolute Windows paths for all file operations.

> **Precondition:** Waves 1 and 2 are merged into `main` (branches: `feat/security-hardening`, `feat/chat-experience`, `feat/ingestion-overhaul`, `feat/study-tools`, `feat/frontend-polish`). You work **directly on `main`** in the main repo — this session runs ALONE. If any branch listed above is NOT yet merged, merge it yourself first (order: security → chat → ingestion → study → polish), resolving conflicts with the ownership rules in `parallel-plan/PLAN.md` (in `documents.py`: Session 1 owned serve/delete, Session 3 owned upload/status — keep both sides).

## Context

You are the last of a 7-session plan. Read first: `parallel-plan/PLAN.md` (the whole plan + what each session delivered), `parallel-plan/TESTING.md`, `parallel-plan/INGESTION-API.md`. The five feature branches were developed in parallel worktrees against overlapping-at-the-edges code; your job is to make the union actually work, prove it end-to-end, and cut a release.

## Tasks

### 1. Migration chain sanity (do first)
`cd backend`; `alembic heads` must print exactly ONE head. Expected linear chain: `0e8f9682ceca` → `b7f3a2c9d1e4` → `c3d8e1f29a47` → Session 1's (`add_user_is_admin`) → Session 3's (`add_document_ingestion_status`) → Session 2's (only if it created one) → Session 4's (study tables). If multiple heads exist, re-chain by editing `down_revision` values into that order. Then prove it: create a fresh scratch database and run `alembic upgrade head` — zero errors. Also run `alembic upgrade head` against a database that was at `c3d8e1f29a47` (simulating an existing install).

### 2. Cross-session seams (verified integration risks — check each)
- `documents.py` upload calls Session 1's `ensure_can_set_global` (or equivalent) from `services/access.py` — Session 3 may have left a `# MERGE-NOTE` inline check instead; unify. Grep the whole backend for `MERGE-NOTE` and resolve every one.
- Rate limiter (Session 1, `app/core/ratelimit.py` or similar): apply sensible limits to the LLM-cost endpoints that didn't exist when it was built — chat/stream, page chat, study generation endpoints (e.g. `30/minute` chat, `10/hour` generations — your judgment).
- Session 2's SSE streaming vs Session 1's middleware (CORS/limiter): stream still works with both applied.
- Session 5's status-chip UI against Session 3's ACTUAL response shapes (it was built from `INGESTION-API.md` — verify reality matches the doc).
- Session 4's quiz "source page" links vs Session 2's final viewer component API — wire deep-links from quiz review into the chat page viewer if a clean hook exists (Session 4's report suggests how); otherwise leave as text and note it.
- Frontend shared files merged from Sessions 4 + 5 (router, `services.ts`, `types/index.ts`, `AppHeader.vue`, `AppIcon.vue`): no duplicate keys/routes/icons, nav renders sanely.
- `requirements.txt`: any packages added by sessions are pinned; `pip install -r requirements-dev.txt` into a FRESH venv succeeds.

### 3. Full automated pass
- Backend: `pytest` — the ENTIRE suite green (access matrix, conversations, ingestion, study, auth). Fix real failures properly (root cause, not test deletion — deleting a test requires justification in the report).
- Frontend: `npm ci`, type-check, `npm run build`, `npm run test:unit` — green.
- Lint: `ruff check backend/` clean (or justified per-file ignores).

### 4. E2E smoke — full stack in a real browser (mandatory)
Bring up the full stack (either `docker compose -f docker/docker-compose.yml up --build` — fix compose if the new env vars broke it — or db-in-docker + local uvicorn + `npm run dev`). Set `ADMIN_EMAILS` to cover one test account. Then execute this script in a browser, fixing anything broken as you go:
1. Register user A (weak password rejected; then a valid one) → login → add Gemini API key (invalid key rejected with clear message if a real key isn't available to you — otherwise use the real key from `backend/.env` if present).
2. Create subject → create folders → upload a small PDF (5–10 pages) → watch status chips progress to completed → move doc between folders (DnD + keyboard "Move to…").
3. Chat: ask a question → answer STREAMS progressively → citations render and clicking one jumps the viewer to the page → "Ask about this page" works → conversation appears in history → rename it → refresh page → conversation restored → delete it.
4. Study: generate a study guide → renders; generate a 5-question quiz → take it → grading + review with sources; generate flashcards → review 3 cards with grades → due counts update.
5. Security spot-checks: logout → protected routes redirect; user B (non-member) cannot fetch user A's document (serve endpoint → 403/404) nor conversation (404); `/static/uploads/...` direct fetch → 404; non-admin cannot publish a subject globally; upload a file named `x" onmouseover=alert(1).pdf` → no script execution anywhere it renders.
6. Failure paths: kill the backend mid-chat-stream → UI shows an error, not a hang; upload a non-PDF renamed to `.pdf` → clean 422 message; unknown URL → 404 page.

### 5. Final security sweep (audit checklist)
Re-verify each originally-found vulnerability is dead (grep + curl, not trust): unauth static uploads; upload path traversal; conversation IDOR (agent + router); conversation privacy (list/detail filtered by user); is_global escalation; CORS wildcard+credentials; GET /users/ enumeration; password min length; missing rate limits on auth + LLM endpoints; Fernet/JWT single-secret; citation-title XSS; tsquery-punctuation 500. Any survivor: fix it now.

### 6. Documentation & release
- **README.md** full refresh: feature list (streaming chat with citations, page chat, background ingestion with progress, folders/membership/admin, quizzes/flashcards-SRS/study guides), updated env-var table (`CORS_ORIGINS`, `ADMIN_EMAILS`, `ENCRYPTION_KEY`, `MAX_UPLOAD_SIZE_MB`, `MAX_PDF_PAGES`, `INGESTION_CONCURRENCY`; Redis/SMTP now optional — remove the stale "Compose lacks Redis" caveat if Redis was removed), accurate setup/run steps for both manual and Docker paths, a short API overview, correct Python version.
- Verify `docker compose up --build` works cold on the final code (new env vars threaded into compose/backend Dockerfile as needed).
- Ensure `.env.example` is complete and every value has a comment.
- Clean up: `git worktree list` — remind in the report that stale worktrees can be removed (`git worktree remove <path>`; do NOT force-remove any worktree that has uncommitted changes — report instead). Delete merged branches only if fully merged (`git branch -d`, never `-D`).
- Commit everything in logical commits on `main`; finish with `git tag v1.0.0`. Do NOT push anywhere.

## Definition of done

- One linear migration head proven on fresh + existing DBs; all MERGE-NOTEs resolved; full backend+frontend test suites and builds green; the entire E2E script passes in a real browser; security checklist fully verified; README/compose accurate; `v1.0.0` tagged on a clean `main`.

## Final report

Deliver: merge/conflict summary (if you merged), final migration chain, every integration bug found and its fix, E2E script results step-by-step (pass/fixed/blocked), security checklist results, test/build status, and a short "known limitations / future work" list (e.g. in-process queue doesn't survive restarts — re-ingest covers it; no refresh tokens; single-node only).
