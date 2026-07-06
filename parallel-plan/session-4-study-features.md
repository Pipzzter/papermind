# Session 4 — Study Features: Quizzes, Flashcards, Study Guides

You are working on **PaperMind**, a RAG-based study assistant at `C:\Users\pipoj\PycharmProjects\papermind`. Work **autonomously to completion**: do not ask the user questions; make reasonable decisions and list them in your final report. Use absolute Windows paths for all file operations.

> **Precondition:** Wave 1 (security, chat, ingestion branches) has been merged to `main`. You branch from that updated `main`. If `git log` doesn't show those merges, STOP and report.

## Context

- **Backend** (`backend/`): FastAPI + async SQLAlchemy (asyncpg/Postgres) + pgvector. `app/services/agents/llm_client.py` = Gemini client with per-user encrypted API keys (users without a key get 403s on LLM features — reuse that pattern). `app/services/agents/rag_chat/retriever.py` = hybrid retrieval over `document_chunks` (chunks carry document_id, page_number, content). Documents belong to subjects (with optional folder tree, `models/folder.py`); access control via `app/services/access.py` (owner/member/global; admin role exists after Wave 1). Chat streams via SSE (Session 2 added the pattern — copy it for long generations). Ingestion is background with status polling (Session 3). Alembic head: run `alembic heads` in your worktree and chain from whatever single head exists after the Wave-1 re-chain.
- **Frontend** (`frontend/`): Vue 3 + Vite + TS + Pinia + Tailwind v4 (dark "Scholarly Aurora" theme — reuse tokens/utilities from `src/assets/main.css`: `.btn-primary`, `.btn-ghost`, `.card`, `.markdown`, `.scroll-thin`). Router in `src/router/index.ts` (auth guard via `meta.public`). API layer: `src/api/client.ts` + `src/api/services.ts`. Icons: `src/components/ui/AppIcon.vue` (add new icon names to its map as needed). Read `parallel-plan/TESTING.md` for test setup.
- Session 5 runs in parallel with you (frontend polish: library/profile/chat-page wiring). Keep to YOUR routes/files; shared files (router, services.ts, types, AppHeader) — additive edits only.

## Setup (do this first)

```powershell
git -C C:\Users\pipoj\PycharmProjects\papermind worktree add C:\Users\pipoj\PycharmProjects\papermind-wt-study -b feat/study-tools main
```

Work exclusively in `C:\Users\pipoj\PycharmProjects\papermind-wt-study`. Backend venv + `npm ci` per `parallel-plan/TESTING.md`.

## File ownership

**You own (all NEW files):** `backend/app/models/study.py` (or split files), `backend/app/schemas/study.py`, `backend/app/services/study/**` (generation + grading + SRS logic), `backend/app/api/v1/routers/study.py`, one alembic migration, `frontend/src/pages/StudyPage.vue` + `frontend/src/components/study/**` + `frontend/src/stores/study.ts`.

**Shared files — additive-only edits:** router registration in `backend/app/api/v1/routers/__init__.py`, one route block in `frontend/src/router/index.ts`, new API namespace in `src/api/services.ts`, new types in `src/types/index.ts`, one nav link in `src/components/layout/AppHeader.vue`, new icons in `AppIcon.vue`.

**You must NOT touch:** existing routers/services/models (chat, documents, subjects, ingestion, access), `ChatPage.vue` and `components/chat/**`, `LibraryPage.vue`/`ProfilePage.vue`/`HomePage.vue`, `client.ts`, `main.css` (use existing tokens).

## Feature specs

All generation uses the requesting user's Gemini key via the existing `llm_client` surface (import it, don't modify it). Scope selector for all three features: whole subject, a folder (recursive), or a single document — resolve to a chunk set via SQL (chunks of completed documents only). Generated artifacts are **private to the creating user** (user_id on every table) even in shared subjects. Never block the event loop; long generations follow the SSE or background patterns already in the codebase.

### A. Study guides / summaries
- Tables: `study_guides` (id, user_id, subject_id, scope info: document_id/folder_id nullable, title, content_md, created_at, status pending/generating/completed/failed).
- Generation: map-reduce over chunks — summarize per document/section (respect page order), then synthesize one markdown guide: key concepts, definitions, section summaries, page references like `(p. 12)`.
- Endpoints: `POST /study/guides` (create+generate), `GET /study/guides?subject_id=`, `GET /study/guides/{id}`, `DELETE`. Generation may run as a background task with status polling (reuse Session 3's queue if cleanly reusable, else a scoped `asyncio.create_task` with status updates — your call, document it).
- UI: guides list + reader (rendered markdown with the existing `.markdown` styles), "Generate guide" flow with scope picker, status indicator while generating.

### B. Quiz generation & taking
- Tables: `quizzes` (id, user_id, subject_id, scope, title, status, created_at), `quiz_questions` (id, quiz_id, type `mcq|short_answer`, question, options JSONB nullable, correct_answer, explanation, source_document_id, source_page), `quiz_attempts` (id, quiz_id, user_id, started_at, finished_at, score), `quiz_answers` (id, attempt_id, question_id, given_answer, is_correct, feedback).
- Generation: user picks scope + question count (5–20) + mix; sample chunks across the scope (spread over pages/documents, don't just take the first N); prompt Gemini for strict-JSON questions each with explanation + source page. Validate/parse defensively; drop malformed items; fail the quiz artifact only if too few valid questions.
- Taking: start attempt → answer one-by-one or all-at-once (your call — pick one and polish it). MCQ graded locally; short answers graded by Gemini (rubric prompt → correct/partial/incorrect + one-line feedback). Score + per-question review at the end, each question linking to its source page in the chat viewer (`/chat/:subjectSlug` — link with document + page query params ONLY if that already exists; otherwise show "DocName, p. X" as text and note the deep-link idea in your report for Session 5/6).
- Endpoints under `/study/quizzes`: create/generate, list, get (without answers pre-attempt), start attempt, submit answers, get attempt results, delete quiz.

### C. Flashcards with spaced repetition (SM-2)
- Tables: `flashcard_decks` (id, user_id, subject_id, scope, name, status, created_at), `flashcards` (id, deck_id, front, back, source_document_id, source_page), `flashcard_reviews` or SRS state on the card (user_id, ease_factor default 2.5, interval_days, repetitions, due_at, last_reviewed_at).
- Generation: from scoped chunks, prompt for concise Q→A cards (front ≤ ~120 chars, back ≤ ~400), dedupe near-identical fronts, cap per generation (~50).
- SRS: classic **SM-2** — grades Again/Hard/Good/Easy (0,3,4,5): update ease factor (floor 1.3), repetitions, interval (1d, 6d, then interval×EF; Again resets), `due_at = now + interval`. Implement as a pure, unit-tested function in `services/study/srs.py`.
- Endpoints under `/study/decks`: create/generate, list (with due counts), get cards, review-next batch (`due_at <= now`, order by due_at, limit), submit review grade, delete deck, manual card add/edit/delete.
- UI: deck list with due badges; review mode — card flip (front → reveal back), four grade buttons with keyboard shortcuts (1–4, space to flip), session summary; source page shown on card back.

### D. Study area UI
- New route `/study/:subjectSlug` (auth-required) → `StudyPage.vue` with three tabs: **Guides / Quizzes / Flashcards**, subject picker consistent with existing patterns (resolve slug → subject via the existing subjects API). Add "Study" to `AppHeader.vue` nav. Empty states with a "Generate…" CTA; a shared scope-picker component (subject/folder/document dropdown-tree using existing folder/document list APIs); friendly 403 banner if the user has no Gemini key (match the pattern used in chat/upload).
- Loading/skeleton, error, and generating states everywhere; Pinia store `stores/study.ts` for lists + due counts.

## Migration rule

Exactly **one** migration for all study tables. `down_revision` = the current single head on your branch (run `alembic heads`). Verify `alembic upgrade head` on a fresh scratch DB.

## Testing requirements

- Unit: SM-2 scheduler (all grade paths, EF floor, reset), quiz JSON parsing/validation (malformed → dropped), chunk-sampling spread, MCQ local grading.
- API (mock ALL Gemini calls at the llm_client boundary): generate/list/get/delete for each artifact; ownership (user B cannot see user A's guide/quiz/deck → 404); attempt flow scores correctly; review flow updates SRS state and due counts; no-key user → 403 with clear detail.
- `pytest` green, `npm run build` + type-check green. Manual browser pass with a real key if available (generate each artifact type on a small doc); report if skipped.

## Definition of done

- All three features usable end-to-end in the browser from `/study/:subjectSlug`; artifacts private per user; one verified migration; tests green.
- Work committed to `feat/study-tools` in logical commits. Do not merge to `main`; do not push to any remote.

## Final report

List: tables + migration filename, all endpoints, generation prompt strategies, SRS parameters, UI routes/components, decisions (e.g. quiz-taking flow chosen, background vs inline generation), shared-file edits made (router/services/types/AppHeader/AppIcon — exact locations, for merge review), and follow-up ideas you deliberately skipped.
