# Session 5 — Frontend Completion & Polish

You are working on **PaperMind**, a RAG-based study assistant at `C:\Users\pipoj\PycharmProjects\papermind`. Work **autonomously to completion**: do not ask the user questions; make reasonable decisions and list them in your final report. Use absolute Windows paths for all file operations.

> **Precondition:** Wave 1 (security, chat, ingestion branches) has been merged to `main`. You branch from that updated `main`. If `git log` doesn't show those merges, STOP and report. Read `parallel-plan/INGESTION-API.md` (written by Session 3) before starting — the ingestion status UI is built strictly against it.

## Context

- **Frontend** (`frontend/`): Vue 3 + Vite 6 + TS + Pinia + Tailwind v4 (dark "Scholarly Aurora" theme; tokens/utilities in `src/assets/main.css`). Router with auth guards (`meta.public`), Pinia stores `auth.ts` + `materials.ts` (subject list + per-subject folders/docs cache with optimistic tree moves), fetch wrapper `src/api/client.ts` (JSON/form/blob + `ApiError` with `.status`), services in `src/api/services.ts`. Pages: Home, Library, Chat (refactored by Session 2 into `components/chat/**` subcomponents — read its final layout first), Login, Register, Profile.
- **Backend truths after Wave 1** (build against these): upload returns **202 immediately** with `Document(status=pending)`; documents carry `status/pages_processed/page_count/error_message`; `GET /documents/{id}/status` + `POST /documents/{id}/reingest` exist; `DELETE /subjects/{id}` exists (owner/admin); `/users/me` includes `is_admin`; only admins may set `is_global`; document delete endpoint existed all along (`documentsApi.delete` in `services.ts:140` — never wired into UI).
- Session 4 runs in parallel (new Study area: `StudyPage.vue`, `components/study/**`, its own store/routes). Shared files (router, services.ts, types, AppHeader, AppIcon) — keep your edits additive; do not restructure them.

## Setup (do this first)

```powershell
git -C C:\Users\pipoj\PycharmProjects\papermind worktree add C:\Users\pipoj\PycharmProjects\papermind-wt-polish -b feat/frontend-polish main
```

Work exclusively in `C:\Users\pipoj\PycharmProjects\papermind-wt-polish`. `npm ci` in `frontend/`; backend venv per `parallel-plan/TESTING.md` (you need the API running for browser verification: `docker compose -f docker/docker-compose.yml up -d db`, run migrations, `uvicorn app.main:app` from `backend/`).

## File ownership

**You own:** `frontend/src/pages/LibraryPage.vue`, `HomePage.vue`, `ProfilePage.vue`, `components/home/**`, `components/profile/**`, `components/ui/**`, `components/layout/**`, `layouts/**`, `stores/materials.ts`, the upload/tree/status parts of the chat page (`SubjectTree.vue`, `MaterialTree*.vue`, upload UI — coordinate with Session 2's refactored layout, which is merged before you branch), `src/router/index.ts` (404 route), non-chat/non-study sections of `services.ts` + `types/index.ts`.

**You must NOT touch:** `backend/**` (report gaps instead — one exception below), `components/chat/ChatPanel`/message/streaming components and `stores/chat.ts` (Session 2's, already merged — small integration touches allowed only where the tree/upload meets them), `pages/StudyPage.vue` + `components/study/**` + `stores/study.ts` (Session 4, parallel).

**Exception:** if a small backend gap blocks a task (e.g. a missing field in a list response), you MAY make a minimal additive backend change, flagged with `# MERGE-NOTE` and listed in your report.

## Tasks

### 1. Ingestion status UI (the big one — contract in `parallel-plan/INGESTION-API.md`)
- Upload flow: on 202, insert the document into the tree immediately with a **status chip** (pending → spinner "processing X/Y pages" with percent → done checkmark fade-out, or failed state). Poll the status endpoint (~2s) while any doc in the visible subject is pending/processing; stop when none are. Update `stores/materials.ts` to carry status fields.
- Failed docs: red chip + tooltip with `error_message` + a **Retry** action calling re-ingest (then resume polling). Remove the old "keep this tab open" copy — uploads are backgrounded now; say so ("Processing in background — you can keep working").
- Multi-file: allow selecting multiple PDFs (sequential uploads, each tracked separately).
- Documents that are not `completed` must be un-chattable targets: viewer/"ask about page" disabled with an explanatory tooltip.

### 2. Missing management UI
- **Document delete**: context/hover action on document rows (`documentsApi.delete` exists, `services.ts:140`) with styled confirm modal; optimistic removal + revert on failure (mirror the move/rename patterns in `stores/materials.ts`).
- **Subject edit**: rename + description edit (generic `subjectsApi.update` exists, unused) from Profile and/or subject header — pick natural placements. Publish/unpublish (`is_global`) toggle shown **only when `user.is_admin`** (now in `/users/me`; extend the auth store + `User` type).
- **Subject delete**: wire the new `DELETE /subjects/{id}` (owner/admin) with a type-the-name confirm modal (destructive: cascades documents/chats).
- Hide the `is_global` upload checkbox for non-admins.

### 3. Shared Modal component + dialog hygiene
Build `components/ui/AppModal.vue`: focus trap, Esc-to-close, backdrop click, `role="dialog"` + `aria-modal`, focus restore on close. Migrate `NewSubjectModal` (currently no focus trap/Esc) and replace the raw `window.confirm` folder-delete in `SubjectTree.vue:136` with a styled confirm built on it. Use it for every confirm added in Task 2.

### 4. Known bug/paper-cut fixes (verified findings)
- **404 route**: add catch-all `/:pathMatch(.*)*` → simple themed NotFound page (unknown URLs currently render blank).
- **DnD bug**: document rows forward dragover/drop with the parent folder's id (`MaterialTreeNode.vue:282-284`) causing highlight flicker — fix targeting.
- **LibraryPage duplication**: three ~70-line near-identical card blocks (`LibraryPage.vue:245-292, 333-380, 420-489`) → one card component (an unused `components/home/SubjectCard.vue` exists — adapt or replace it; delete the dead file if unused after).
- **Full-PDF view**: `getFileObjectUrl` (`services.ts:147`) is never used — add "Open full PDF" (new tab via authenticated blob URL) and "Download" actions in the viewer toolbar.
- Dedupe `userInitial` (`AppHeader.vue:13-17` vs `ProfilePage.vue:87-91`) into a small util/composable; remove `allFolderIds` dead code (`materialTree.ts:162`).
- `ProfilePage.vue:32`: subject-load failure only hits `console.error` — add a visible error state + retry.
- Divider: persist width to localStorage; add touch support if cheap (else note as skipped).

### 5. Auth/session polish
- `stores/auth.ts:69-73`: bootstrap network failure currently leaves `user=null` while "authenticated" (header shows "?") — distinguish "server unreachable" (show retry state) from 401 (clear + redirect).
- Parse JWT `exp` client-side: if expired, clear token before the route guard passes instead of waiting for the first 401 bounce.

### 6. Accessibility & consistency pass
- Keyboard alternative for drag-and-drop moves: a "Move to…" action (context menu or kebab) opening a folder-picker modal.
- Modal focus management is Task 3; also: consistent focus-visible rings on interactive tree rows, `aria-expanded` on folder toggles, alt text on page images, form labels on Login/Register/Profile inputs (verify, fix gaps).
- Empty states: every list (subjects, documents, conversations were Session 2's — verify anyway) has a designed empty state, not blank space.

### 7. Frontend test harness (starter, not exhaustive)
Add **Vitest** + `@vue/test-utils` (devDependencies + `npm run test:unit` script + CI job addition to `.github/workflows/ci.yml` — additive edit). Write focused tests: `AppModal` (focus trap/Esc), the status-chip component (renders each status + retry emits), `materials` store (optimistic delete revert), `userInitial` util. This establishes the harness; broad coverage is not the goal.

## Verification (mandatory)

Run the full stack locally (db via docker, backend uvicorn, `npm run dev`) and click through EVERY task's golden path + failure path in a real browser (upload a small PDF and watch chips progress; kill the backend mid-poll to check error handling; test as an admin and a non-admin user — set `ADMIN_EMAILS` for the admin). `npm run build` + type-check + `npm run test:unit` green. If a real Gemini key is unavailable, verify everything except actual ingestion completion and report it.

## Definition of done

- All 7 task groups done; no `window.confirm` left; no regressions in tree DnD/optimistic updates; builds/tests green; browser pass completed.
- Work committed to `feat/frontend-polish` in logical commits. Do not merge to `main`; do not push to any remote.

## Final report

List: components added/changed, store changes, the CI edit, any `# MERGE-NOTE` backend touches, shared-file edits (router/services/types/AppHeader — exact locations for merge review vs Session 4), skipped items with reasons, and issues discovered for Session 6.
