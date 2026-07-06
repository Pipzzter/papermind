# PaperMind — Parallel Completion Plan

This folder contains 7 self-contained session prompts that take PaperMind from its current state (working core, ~7,200 uncommitted lines, critical security holes, incomplete UX, no background processing, thin tests) to a complete, hardened, feature-rich release.

## How to run

1. Open a fresh Claude Code session in `C:\Users\pipoj\PycharmProjects\papermind` (max thinking recommended).
2. Paste the **entire contents** of one `session-N-*.md` file as the first message.
3. Sessions in the same wave run **in parallel** (one Claude Code session each). Each parallel session creates its own git worktree — they never share a working tree.
4. Between waves, **merge** (instructions below), then start the next wave.

## Execution order

```
Session 0  — Foundations            (ALONE, first, works directly on main)
                     |
        ┌────────────┼────────────┐
Session 1        Session 2     Session 3        (WAVE 1 — parallel)
Security         Chat exp.     Ingestion
        └────────────┼────────────┘
              MERGE WAVE 1 → main
                     |
              ┌──────┴──────┐
        Session 4       Session 5                (WAVE 2 — parallel)
        Study feat.     Frontend polish
              └──────┬──────┘
              MERGE WAVE 2 → main
                     |
Session 6  — Integration, QA & release (ALONE, last, on main)
```

## Branches & worktrees

| Session | Branch | Worktree path |
|---|---|---|
| 0 | `main` (direct) | main repo |
| 1 | `feat/security-hardening` | `C:\Users\pipoj\PycharmProjects\papermind-wt-security` |
| 2 | `feat/chat-experience` | `C:\Users\pipoj\PycharmProjects\papermind-wt-chat` |
| 3 | `feat/ingestion-overhaul` | `C:\Users\pipoj\PycharmProjects\papermind-wt-ingestion` |
| 4 | `feat/study-tools` | `C:\Users\pipoj\PycharmProjects\papermind-wt-study` |
| 5 | `feat/frontend-polish` | `C:\Users\pipoj\PycharmProjects\papermind-wt-polish` |
| 6 | `main` (direct) | main repo |

## Merging a wave

After all sessions in a wave report done (each leaves committed work on its branch):

```powershell
# In the main repo, Wave 1:
git checkout main
git merge --no-ff feat/security-hardening
git merge --no-ff feat/chat-experience
git merge --no-ff feat/ingestion-overhaul
```

**Known overlap (Wave 1):** `backend/app/api/v1/routers/documents.py` — Session 1 owns the *serving/delete* endpoints, Session 3 owns the *upload/status* endpoints. Conflicts there resolve by keeping BOTH sides' changes (different functions). `backend/app/schemas/document.py` may conflict similarly.

**Alembic re-chain (critical):** Sessions 1, 3, 4 each add one migration with `down_revision = "c3d8e1f29a47"` (the head when they branched). After merging, the chain must be LINEAR. Fix by editing `down_revision` in merge order:

```
c3d8e1f29a47 → <session-1 migration> → <session-3 migration> → <session-4 migration>
```

Verify with `alembic heads` (must print exactly one head) and `alembic upgrade head` against a fresh DB. Session 6 double-checks this, but fix it at merge time.

Wave 2 merge is the same pattern (`feat/study-tools`, then `feat/frontend-polish`); overlaps are limited to `frontend/src/router/index.ts`, `AppHeader.vue`, `services.ts`, `types/index.ts` — additive on both sides, keep both.

After each wave merge, delete worktrees if you like: `git worktree remove <path>` and `git branch -d <branch>`.

## What each session delivers

- **0 — Foundations:** commits the 7,200-line WIP, `.gitattributes`, gitignore uploads dir, pins deps, makes dead-required settings (Redis/SMTP) optional, repairs the test infrastructure (Postgres-backed, parallel-safe), adds GitHub Actions CI, fixes small correctness bugs (tsquery crash, register 400→409, vite proxy env, `<html lang>`), writes `parallel-plan/TESTING.md` for later sessions.
- **1 — Security & backend hardening:** kills unauthenticated `/static/uploads`, CORS wildcard, user enumeration, weak password policy; adds rate limiting, `is_admin` role (admin-only `is_global`), separate encryption key, DELETE /subjects, N+1 fix, health checks, access-control test matrix.
- **2 — Chat experience:** SSE streaming end-to-end, conversation ownership fixes (IDOR), conversation history sidebar with delete/rename, fixes the dead "Ask about this page" button, fixes the citation XSS, refactors the ChatPage monolith into components.
- **3 — Ingestion overhaul:** background ingestion with status/progress tracking (pending/processing/completed/failed + migration), parallel Gemini page calls with retries, upload endpoint hardening (uuid filenames, size/type/magic validation, 202 response), re-ingest endpoint, startup recovery, orphan cleanup.
- **4 — Study features:** quiz generation with grading + source-page citations, flashcards with SM-2 spaced repetition, per-document/folder study guides; new `/study/:subjectSlug` area in the frontend.
- **5 — Frontend polish:** ingestion status UI (chips + polling + retry), document delete + subject edit/delete UI, shared Modal with focus trap, 404 page, LibraryPage dedup, DnD bug fix, full-PDF view/download, a11y pass, admin-aware UI.
- **6 — Integration, QA & release:** verifies merges + migration chain, runs full test suites, docker-compose E2E smoke of every feature in a real browser, fixes integration bugs, updates README, final security sweep against the audit checklist, tags `v1.0.0`.

## Global rules (baked into every prompt)

- Work **autonomously to completion** — no questions back to the user; make reasonable decisions and document them in the final report.
- Absolute Windows paths for all file operations.
- Stay strictly inside your file-ownership list; the plan depends on it.
- Commit in logical increments on your branch; never commit to `main` (except Sessions 0 and 6).
- Everything you build must have tests where the testing infra supports it, and `pytest` + `npm run build` must pass before you report done.
