# PaperMind — UI/UX Overhaul & Collaboration Pivot (Plan v2)

This folder contains 7 self-contained session prompts that take PaperMind from v1.0 to a
collaboration-ready release: full UX audit fixes, Knowledge Library redesign (with filters and a
"Subject → Space" rename), a ChatGPT-style chat redesign, multi-format uploads (PDF + Markdown +
TXT + images) with an explicit public/private choice, Google sign-in, real user avatars (top-right
everywhere and inside chat messages), and a Gemini-key show/hide toggle.

The prompts are written to be executed by **Claude Opus 4.8** sessions. Every session prompt
embeds *verified* facts with exact `file:line` references gathered during planning — sessions
should trust them (spot-checking is fine) and **not** re-explore the repo broadly; that is where
the token savings come from.

Two companion documents are the shared source of truth — every session reads them first:

- **`DECISIONS.md`** — product/design decisions (terminology, visibility model, Google auth
  approach, UI conventions). Sessions must not re-litigate these.
- **`CONTRACTS.md`** — exact API/type contracts for everything new or changed. Parallel sessions
  build against these shapes without coordinating.

## How to run

1. Open a fresh Claude Code session (model: **Opus 4.8**, max thinking recommended) in
   `C:\Users\pipoj\PycharmProjects\papermind`.
2. Paste the **entire contents** of one `session-N-*.md` file as the first message.
3. Sessions in the same wave run **in parallel** (one Claude Code session each). Each parallel
   session creates its own git worktree — they never share a working tree.
4. Between waves, **merge** (instructions below), then start the next wave.

## Execution order

```
Session 0  — Foundations & shared primitives   (ALONE, first, directly on main)
                      |
        ┌─────────────┼─────────────┐
Session 1         Session 2     Session 3       (WAVE 1 — parallel)
Identity &        Library       Multi-format
Google login      redesign      ingestion & upload
        └─────────────┼─────────────┘
               MERGE WAVE 1 → main
                      |
               ┌──────┴──────┐
         Session 4       Session 5              (WAVE 2 — parallel)
         Chat redesign   Quality & audit fixes
               └──────┬──────┘
               MERGE WAVE 2 → main
                      |
Session 6  — Integration, QA & release          (ALONE, last, on main)
```

Wave 2 is deliberately AFTER wave 1: the chat redesign (S4) mounts the upload modal and viewer
built by S3 and the `UserMenu`/avatar built by S0/S1; the audit-fix pass (S5) polishes final
surfaces instead of code that is about to be replaced.

## Branches & worktrees

| Session | Branch | Worktree path |
|---|---|---|
| 0 | `main` (direct) | main repo |
| 1 | `feat/identity-google` | `C:\Users\pipoj\PycharmProjects\papermind-wt-identity` |
| 2 | `feat/library-redesign` | `C:\Users\pipoj\PycharmProjects\papermind-wt-library` |
| 3 | `feat/multi-format-ingestion` | `C:\Users\pipoj\PycharmProjects\papermind-wt-formats` |
| 4 | `feat/chat-redesign` | `C:\Users\pipoj\PycharmProjects\papermind-wt-chat2` |
| 5 | `feat/ux-quality` | `C:\Users\pipoj\PycharmProjects\papermind-wt-quality` |
| 6 | `main` (direct) | main repo |

## Migrations rule (replaces the v1 re-chain pain)

**Only Session 0 creates Alembic migrations.** It adds ONE migration chaining from the current
head `e5b9c3f1a8d2` (identity columns + `documents.file_type`). No other session may add a
migration — if a session hits a schema need, it must STOP that sub-task and report it instead.
Result: `alembic heads` stays single-headed with zero merge surgery.

## Merging a wave

After all sessions in a wave report done (each leaves committed work on its branch):

```powershell
# Wave 1, in the main repo:
git checkout main
git merge --no-ff feat/identity-google
git merge --no-ff feat/library-redesign
git merge --no-ff feat/multi-format-ingestion

# Wave 2:
git merge --no-ff feat/chat-redesign
git merge --no-ff feat/ux-quality
```

**Known overlaps (all additive — resolve by keeping BOTH sides):**

- Wave 1: `frontend/src/api/services.ts` (S1 touches `authApi`/`usersApi`; S2 `subjectsApi`;
  S3 `documentsApi`), `frontend/src/types/index.ts` (each adds its own interfaces/fields),
  `backend/.env.example` + `frontend/.env.example` (S1 adds Google vars), `requirements.txt`
  (S1 adds `google-auth`). Different regions; keep both sides.
- Wave 1: `backend/app/services/access.py` — S3 rewrites the *document* rules
  (`document_accessible`, new `visible_document_ids`); S1/S2 do not touch this file.
- Wave 2: `frontend/src/types/index.ts` again (S4 adds `ConversationSummary`), otherwise S4
  (chat) and S5 (study/profile/backend strings) are disjoint by design.

After each wave merge run: backend `pytest`, frontend `npm run build` + `npm run test:unit`,
and `alembic upgrade head` against a fresh DB before starting the next wave.
Optionally delete worktrees: `git worktree remove <path>` and `git branch -d <branch>`.

## What each session delivers

- **0 — Foundations:** commits the pending Gemini-embedder WIP; the single migration
  (`users.google_id`, `users.avatar_url`, nullable `hashed_password`, `documents.file_type`);
  opens publishing to all users (drops the admin-only `is_global` gate); shared frontend
  primitives every later session uses (`UserAvatar`, toast system, `UserMenu` extraction,
  `FormField` error prop, per-route page titles); global resilience (fetch timeouts, bootstrap
  timeout, app-level error boundary); commits this plan folder.
- **1 — Identity & Google login:** `POST /auth/google` (Google Identity Services ID-token flow),
  account linking by verified email, avatar images top-right, Gemini-key reveal endpoint + eye
  toggle on the settings page, auth-page polish (redirect handling, confirmations, toasts).
- **2 — Library redesign:** the Library becomes "Knowledge Spaces" — search, tabbed
  My spaces / Community views, filter chips + sorting, clickable cards that open the space,
  publish/unpublish for every user with consequence-explaining confirms, create-space from the
  Library, backend N+1 fix + subject schema validation caps, terminology rename in scope.
- **3 — Multi-format ingestion & upload UX:** backend accepts PDF/MD/TXT/PNG/JPEG/WebP with
  per-format magic validation and ingestion strategies; per-document visibility semantics inside
  public spaces ("shared" vs "only me") enforced in listing AND retrieval; the new `UploadModal`
  with drag-drop, per-file progress, and the explicit public/private prompt; the document viewer
  renders all four format families.
- **4 — Chat redesign:** ChatGPT-style left conversation sidebar (global list, grouped by
  recency, rename/delete/close, search), space-switching breadcrumb, materials panel with a
  prominent "Add material" CTA, user avatar in the chat header AND on messages, timestamps, copy,
  retry-on-error, mid-stream persistence fixes (no more vanishing turns).
- **5 — Quality & audit fixes:** the remaining audit items — study-area confirmations/busy
  states/error surfacing, polling cancellation, `GenerateModal` rebuilt on `AppModal`, member
  management confirms + stale counts, backend validation caps + user-facing "subject → space"
  strings, request-guard fixes, final terminology and a11y sweep.
- **6 — Integration, QA & release:** merge verification, full suites, docker-compose E2E browser
  smoke of every golden path (including a two-account share/join flow), README + env docs
  (Google client ID setup), tag `v1.1.0`.

## Global rules (baked into every prompt)

- Work **autonomously to completion** — no questions back to the user; make reasonable decisions
  within `DECISIONS.md` and document them in the final report.
- Absolute Windows paths for all file operations.
- Read `parallel-plan-v2/DECISIONS.md` and `parallel-plan-v2/CONTRACTS.md` before writing code.
- Stay strictly inside your file-ownership list; the plan depends on it.
- No new Alembic migrations outside Session 0.
- Commit in logical increments on your branch; never commit to `main` (except Sessions 0 and 6);
  never push to any remote.
- Everything you build must have tests where the infra supports it (`parallel-plan/TESTING.md`
  describes the Postgres-backed backend test setup); `pytest`, `npm run build`, and
  `npm run test:unit` must pass before you report done.
