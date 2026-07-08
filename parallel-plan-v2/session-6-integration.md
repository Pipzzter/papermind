# Session 6 — Integration, QA & release

You are working on **PaperMind** at `C:\Users\pipoj\PycharmProjects\papermind`. Work
**autonomously to completion**; absolute Windows paths. **Read** `parallel-plan-v2/DECISIONS.md` +
`CONTRACTS.md` + every session's final report first. You run **alone, directly on `main`**, after
BOTH waves are merged. No worktree.

> **Precondition:** All of `feat/identity-google`, `feat/library-redesign`,
> `feat/multi-format-ingestion`, `feat/chat-redesign`, `feat/ux-quality` are merged to `main`. If
> not, STOP and report which are missing.

## Tasks

### 1. Verify the merges & migration chain
- `alembic heads` prints exactly ONE head; `alembic upgrade head` on a fresh DB succeeds
  (only Session 0 added a migration, so this should be clean — confirm).
- Grep for merge scars (`<<<<<<<`, `=======`, `>>>>>>>`) across the tree; resolve any.
- Confirm the additive shared files reconciled correctly: `frontend/src/api/services.ts` has ALL of
  `authApi.google`/`usersApi.getGeminiKey` (S1), the subjects changes (S2),
  `documentsApi`+`file_type` (S3), `chatApi.listAllConversations` (S4); `frontend/src/types/index
  .ts` has `User.avatar_url` (S0), `DocumentInfo.file_type` (S3), `ConversationSummary` (S4);
  `requirements.txt` has `google-auth`; `.env.example` files have `GOOGLE_CLIENT_ID` /
  `VITE_GOOGLE_CLIENT_ID`; `access.py` has BOTH the open-publishing change (S0) and the per-doc
  visibility rule (S3) coherently.

### 2. Full test + build suites
- Backend `pytest` green (start the DB via docker if needed). Frontend `npm run build`
  (type-check + build) + `npm run test:unit` green. Fix integration breakages (import drift, type
  mismatches at the seams). Any fix here is a normal commit on `main`.

### 3. docker-compose E2E browser smoke (every golden path)
Bring up the stack (`docker compose -f docker/docker-compose.yml up -d`, migrations, backend,
frontend) and drive a real browser through: register/login (+ Google button visible only when
configured), avatar top-right, create a Space, publish it, upload one of EACH format
(pdf/md/txt/png) choosing public/private, watch ingestion chips reach completed, chat with citations
+ the multi-format viewer, open/rename/delete/reopen conversations in the left sidebar, message
copy/retry/timestamp/avatar, the Gemini-key eye toggle, study guide/quiz/deck generate + delete
(with confirm), and a **two-account share/join flow** (user A publishes a Space + a "Shared" doc and
an "Only me" doc; user B adds the Space, sees only the shared doc, and cannot retrieve the private
one). Record what passed; fix integration bugs found. If no Gemini/Google creds, verify everything
those don't gate and clearly report the gaps.

### 4. Docs & release
- Update `README.md`: multi-format support, Knowledge Spaces + open publishing + per-doc visibility,
  Google sign-in setup (obtaining a `GOOGLE_CLIENT_ID`, setting backend `GOOGLE_CLIENT_ID` +
  frontend `VITE_GOOGLE_CLIENT_ID`), avatars, the chat redesign, and the Gemini-key reveal. Note
  known gaps (community moderation, custom avatar upload, light mode) as future work.
- Ensure `.env.example` (both) documents every new var. Update any screenshots/feature list.
- Final security/consistency sweep against the audit: no `window.confirm` left; destructive actions
  confirmed; no swallowed errors on user-facing mutations; page titles present; per-doc visibility
  actually enforced in retrieval (spot-check the SQL/filter).

### 5. Tag
Commit the docs, then tag `v1.1.0` (annotated) on `main`. Do NOT push to any remote unless the user
asks.

## Definition of done
Single migration head; all suites green; E2E smoke completed (gaps reported); README + env docs
updated; `v1.1.0` tagged. 

## Final report
A release summary: what shipped per request part (audit, library, chat, Gemini reveal, Google login
+ avatars, multi-format, collaboration-forward decisions), the E2E results table, every integration
bug fixed at merge, and the explicit list of manual-verification gaps (Google/Gemini creds) and
deferred future work.
