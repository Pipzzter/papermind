# Session 5 — Quality & audit fixes

You are working on **PaperMind** at `C:\Users\pipoj\PycharmProjects\papermind`. Work
**autonomously to completion**; absolute Windows paths; **read** `parallel-plan-v2/DECISIONS.md`
(esp. D1 terminology, D8 UI) + `parallel-plan-v2/CONTRACTS.md` + `parallel-plan/TESTING.md` first.

> **Precondition:** WAVE 1 merged to `main`. You run in parallel with Session 4 (chat) — **do NOT
> touch chat files** (`components/chat/**`, `stores/chat.ts`, `chat.py`, `agent.py`). You own the
> study area, profile/members, backend validation + terminology, and the cross-cutting audit fixes
> that don't collide with chat. Uses Session 0's `useToast`/`ConfirmModal`/`AppModal`/`FormField
> .error`. **No migrations.**

## Setup
```powershell
git -C C:\Users\pipoj\PycharmProjects\papermind worktree add C:\Users\pipoj\PycharmProjects\papermind-wt-quality -b feat/ux-quality main
```
Work exclusively in the `-wt-quality` worktree.

## Verified audit findings (trust — each is confirmed at the cited line)
- **Study deletes: no confirm, no busy guard, swallowed errors** — `components/study/GuidesTab.vue`
  (`remove()` 45, empty `catch{}` 48-50, delete btn 116), `QuizzesTab.vue` (48 / 51-53 / 127),
  `FlashcardsTab.vue` (45 / 49-51 / 130). Permanent, credit-costing deletion on one click.
- **`ReviewSession.vue`**: a failed grade (75) sets `error` but the template orders `v-else-if=
  "error"` (133) before the card → one transient failure dead-ends the whole review with no retry.
- **`GenerateModal.vue`** (study): hand-rolled modal (55-111), NOT on `AppModal` — no Esc, no focus
  trap, no scroll lock; backdrop/✕/Cancel active during `submitting` (58/63/95).
- **Study generation polling never cancelled** — `stores/study.ts:180-195` recursive `setTimeout`,
  no stop fn; `StudyPage.vue`/tabs never cancel on unmount/subject-switch (compare
  `materials.ts:333 stopAllPolling`). Keeps mutating cache after leaving.
- **Member management**: `components/profile/SubjectMembers.vue` — `removeMember` (229-241) revokes
  access with no confirm; add/remove mutate local `members` but never update `subject.member_count`
  nor emit `updated` → **stale count** in the header (149) until reload.
- **Gemini key removal** (`ProfilePage.vue:192-201`) deletes the key (breaks chat/upload/study) with
  no confirm.
- **Register** (`RegisterPage.vue:24-27`): password only checked `<8`, no max-128, no confirm field
  (Reset has all three at 49-60) — **NOTE:** Session 1 also touches RegisterPage (Google button +
  redirect). Wave 1 is merged before you branch, so S1's changes are present; make your edits
  additive and in different regions (validation block vs. the button), and re-verify build.
- **No per-route page titles** — Session 0 added the `afterEach` + `meta.title` mechanism; verify
  every route (including any added in Wave 1) has a `meta.title`; fill gaps.
- **`GenerateModal`/study** and general: request-guard on `QuizRunner.vue:53`, `GuideReader.vue:32`,
  `ReviewSession.vue:105` (rapid switch could show stale content — low, add latest-wins if cheap).
- **Terminology (D1)**: user-facing "Subject" → "Space" in the files Session 2 did NOT own:
  `ProfilePage.vue` ("My subjects & sharing", "New subject", empty states 112/210/214/248-251),
  `components/profile/**`, `components/study/**` (`ScopePicker.vue`, `GenerateModal.vue`, tabs,
  `StudyPage.vue`), and remaining backend detail strings in `study.py`/`access.py` that surface in
  the UI. Session 2 renamed `LibraryPage`/`LibrarySubjectCard`/`NewSubjectModal` + `subjects.py`
  strings — do NOT re-touch those; check its final report for exact coverage to avoid conflicts.
- **Backend validation caps** still missing (Session 2 did subjects): `ChatRequest.message`/
  `PageChatRequest.message` (`schemas/chat.py:15,22`) — **owned by chat/Session 4, skip**;
  `FolderCreate.name`/`FolderUpdate.name` (`schemas/folder.py:24,36`) — add max200; study schemas
  are mostly capped already (verify). Add folder-name caps + a test.

## File ownership
**Frontend:** `frontend/src/components/study/**`, `frontend/src/stores/study.ts`,
`frontend/src/pages/StudyPage.vue`, `frontend/src/pages/ProfilePage.vue` (non-Gemini-key sections;
S1 owns the key eye toggle — coordinate: your edits are the member list, subjects section rename,
and the key-**removal** confirm which S1 left as `// FUTURE(S5)`), `frontend/src/components/
profile/**`, `frontend/src/pages/RegisterPage.vue` (validation block only), `frontend/src/router/
index.ts` (page-title gaps only), `frontend/src/components/ui/**` (only if a shared fix is needed —
prefer additive).
**Backend:** `backend/app/schemas/folder.py` (caps), user-facing detail strings in
`backend/app/api/v1/routers/study.py` + any remaining in `access.py` (terminology only — NOT the
visibility logic Session 3 changed).
**Do NOT** touch: chat (`components/chat/**`, `stores/chat.ts`, `chat.py`, `agent.py`), library page
(Session 2), auth backend (Session 1), ingestion (Session 3), `access.py` visibility logic.

## Tasks

### 1. Study area hardening
- Add `ConfirmModal` confirmation to guide/quiz/deck deletion; add per-id busy guards
  (disable+spinner) preventing double-DELETE; surface delete failures via `useToast` instead of
  swallowing.
- Fix `ReviewSession.vue`: a failed grade shows an inline error + lets the user re-grade the same
  card (don't replace the card / dead-end the session).
- Rebuild `GenerateModal.vue` on `AppModal` (focus trap/Esc/scroll-lock) and disable backdrop/✕/
  Cancel while `submitting`.
- Add a `stopPolling`/cancel to `stores/study.ts` and call it on `StudyPage`/tab unmount and subject
  switch (mirror `materials.ts:333`).
- Add latest-wins guards to `QuizRunner`/`GuideReader`/`ReviewSession` loads if cheap.

### 2. Profile / members
- Confirm dialog for `removeMember` and for **Gemini key removal** (both destructive).
- Fix the stale `member_count`: after add/remove, update the local count and emit `updated` so the
  header badge is correct without reload.
- Empty member list: keep the helpful line; ensure the add field is obvious.

### 3. Auth polish (additive to Session 1)
- `RegisterPage.vue`: add max-128 + a confirm-password field + match check (parity with Reset), in a
  region separate from S1's Google button. Wire field-level errors via `FormField.error`.
- Ensure server 422s attach to the offending field where practical (login/register/reset/create).

### 4. Terminology sweep (D1) — the files Session 2 did not own
Rename user-facing "Subject" → "Space" in Profile, `components/profile/**`, `components/study/**`,
`StudyPage.vue`, and the backend detail strings in `study.py` (+ any left in `access.py`). Code
identifiers/types/routes/tables stay. Cross-check Session 2's report to avoid double-editing shared
strings.

### 5. Backend validation + misc
- Folder name caps (`schemas/folder.py`) + test.
- Fill any missing `meta.title` page titles.
- Sweep for remaining destructive actions without confirms and lists without empty states in your
  owned files; fix.

## Verification
Backend `pytest` green (folder caps test). Frontend `npm run build` + `npm run test:unit` green; add
Vitest for a study delete-confirm flow (opens modal, confirms, calls API, toasts) and the member
count update. Manually if feasible: deleting a guide/quiz/deck asks to confirm and toasts; leaving
Study stops polling; removing a member/key confirms; register enforces confirm+max; page titles
change per route.

## Definition of done
All listed audit items fixed in your owned files; terminology sweep complete for your scope; folder
caps + titles done; builds/tests green. Commit to `feat/ux-quality`; no merge; no push.

## Final report
Every file changed, exact terminology instances renamed (so Session 6 can confirm none are left),
the coordination points with Session 1 (RegisterPage regions, key-removal confirm) and Session 4
(you avoided chat), CONTRACTS deviations, and any residual audit items for Session 6.
