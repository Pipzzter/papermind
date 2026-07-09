# Session 4 — The Space page (split-screen materials + preview + activity)

You are working on **PaperMind** at `C:\Users\pipoj\PycharmProjects\papermind`. Work
**autonomously to completion**; absolute Windows paths. Read `parallel-plan-v3/PRODUCT.md`
(§4.8 the Space page — your build spec, plus §4.7 library, §5 demo path),
`parallel-plan-v3/DECISIONS.md` (D5, D8, D9), `parallel-plan-v3/CONTRACTS.md` (C3, C4, C5, C6,
C7), and `parallel-plan-v3/DESIGN.md` (§5–§7 chips/cards/identity, §8 shell, §10 contrast).

> **Precondition:** WAVE 1 is merged to `main`. You depend on: Session 1's `InviteManagerModal`
> + `invitesApi`; Session 2's `subjectsApi.getByOwnerSlug` (the Space resolver), `uploaded_by`
> on documents, `owner` on subjects, `subjectsApi.activity`/`membersSummary`,
> `ActivityEventInfo`/`MemberSummary` types, and any `formatActivity` helper; Session 0's
> `UserChip`, `SplitPane`, `AppHeader` v2, `useTheme`. If `SplitPane`, `invitesApi`,
> `subjectsApi.getByOwnerSlug`, or `subjectsApi.activity` are missing from `main`, STOP and
> report. **No migrations; no new endpoints** — you consume Wave-1 APIs only.

## Setup
```powershell
git -C C:\Users\pipoj\PycharmProjects\papermind worktree add C:\Users\pipoj\PycharmProjects\papermind-wt-space -b feat/space-page main
```
Work exclusively in the `-wt-space` worktree.

## Verified facts (trust)

- Space resolution uses the **backend resolver** `subjectsApi.getByOwnerSlug(owner, slug)`
  (Session 2, CONTRACTS C3): `200` → the `Subject` (full per-caller `SubjectResponse` incl.
  `owner`, `is_owner`, `is_subscribed`, counts); **403** → private/no-access → `SpaceLockCard`;
  **404** → not-found card. No client-side owner+slug matching. After resolving, call
  `materials.ensureMaterials(subject.id)` for the tree — the materials store fetches docs/folders
  by id independently of `materials.subjects`, so a public space you neither own nor subscribe to
  still loads. (Chat/study still resolve client-side; only this page uses the resolver.)
- `frontend\src\stores\materials.ts` `useMaterialsStore`: `subjects[]`, `loadSubjects()`,
  `ensureMaterials(subjectId)`/`materialsFor(subjectId)` → `{folders, documents, loading, loaded,
  error}`, folder/doc mutations (`createFolder`, `moveDocument`, `deleteDocument`,
  `reingestDocument`, `uploadDocument`), and ingestion polling (`ensurePolling`/`stopPolling`/
  `stopAllPolling`, 2s). Documents now carry `uploaded_by` (Session 2). Reuse this store; do NOT
  fork material logic.
- Existing chat components you REUSE (do not duplicate): `frontend\src\components\chat\
  DocumentViewer.vue` (dispatches by `file_type` → PDF pages / image / markdown / text — this is
  your right-pane preview), `MaterialTree.vue`/`MaterialTreeNode.vue`/`materialTree.ts`
  (`buildTree`), `DocumentStatusChip.vue`, `UploadModal.vue` (multi-format upload; mount behind
  your "Upload" action), `MoveDocumentModal.vue`. `SubjectTree.vue` is chat-specific (multi-space
  tree) — you want the SINGLE-space `MaterialTree` for one space.
- `components\home\LibrarySubjectCard.vue` is a stretched-link card that currently opens chat.
  You change its target to the Space page. `components\profile\SubjectSettingsModal.vue` (owner
  edit/delete) + `SubjectMembers.vue` exist for owner actions.
- `AppHeader` v2 (Session 0) is the standard shell for non-chat pages (so the Space page gets it
  automatically via `DefaultLayout`, which only goes bare for `/chat*` and public routes — verify
  `/space/*` is NOT treated as bare; it isn't, since the check is `startsWith('/chat')`).

## File ownership
**Frontend only.** New `frontend\src\pages\SpacePage.vue`, new
`frontend\src\components\space\` (`SpaceHeader.vue`, `MaterialsTab.vue`, `ActivityTab.vue`,
`AboutTab.vue`, `DocumentRow.vue` or reuse MaterialTree with an uploader-chip slot,
`MemberAvatarStack.vue`, `SpaceLockCard.vue`), the `/space/:owner/:subjectSlug` route in
`router\index.ts` (additive), and `LibrarySubjectCard.vue` (retarget its link to the Space
page). New Vitest specs for space resolution + tab rendering + lock/empty states.

> **Merge-safety:** `router\index.ts` is also edited by Session 5 (home route). Add ONLY your one
> route object in a clearly-commented block. Do not touch `ChatPage.vue`/`MaterialsPanel.vue`
> (Session 5). If you need a shared util from Session 2 (`formatActivity`), import it; if Session
> 2 didn't ship it, implement `formatActivity(event)` locally in `components\space\activity.ts`
> and note it (Session 6 dedups).

## Tasks

### 1. Route + resolution + shell
Add `/space/:owner/:subjectSlug` (name `space`, `meta {title:'Space'}`). `SpacePage.vue`: on
mount call `subjectsApi.getByOwnerSlug(owner, subjectSlug)`. States: resolving → skeletons;
**403** → `SpaceLockCard` ("This space is private — ask the owner for an invite link" + Home
link); **404** → not-found card; **200** → the full layout from the returned `Subject`. Uses the
standard `AppHeader` (automatic — `/space/*` is not bare in `DefaultLayout`). Set `document.title`
to the space name via a watch. Then `materials.ensureMaterials(subject.id)` to load the tree.

### 2. Space header (PRODUCT §4.8)
`SpaceHeader.vue`: Playfair space name; `UserChip` for `owner`; visibility badge (Private/Public
per DESIGN §6); `MemberAvatarStack` from `subjectsApi.membersSummary` (avatars + "+N", DESIGN
§7); actions by permission — **Open chat** (btn-primary → `/chat/{owner}/{slug}`), **Study**
(→ `/study/{owner}/{slug}`), **Upload** (members: opens `UploadModal`), **Invite** (owner only:
opens Session 1's `InviteManagerModal`), **Settings** (owner: `SubjectSettingsModal`),
**Subscribe / Add to library** (community viewer of a public space, via `subjectsApi.subscribe`).
Compute "is owner"/"is member"/"is community viewer" from the resolved subject (`is_owner`,
`is_subscribed`, `is_global`).

### 3. Split body — Materials | Activity | About (PRODUCT §4.8, DESIGN §8)
Use `SplitPane` (storageKey `papermind_space_split`). LEFT = a tab strip:
- **Materials**: `MaterialTree` (single space) with each **document row showing an
  `uploaded_by` `UserChip size="xs"`** ("who added this") + relative date + `DocumentStatusChip`.
  Clicking a document selects it → right pane preview. Row actions per permission (move/delete/
  re-ingest via the store; confirms via `ConfirmModal`). Empty: "No materials yet" + Upload CTA
  (members).
- **Activity**: owner/member → list from `subjectsApi.activity(subjectId)` rendered as human
  sentences (`formatActivity`) with actor `UserChip` + relative time, newest first, `.skeleton`
  while loading, "No activity yet" empty. Community non-member → a lock hint ("Join this space to
  see activity") — the endpoint 403s for them, so gate the fetch on membership and render the
  hint instead.
- **About**: description, created date, owner `UserChip`, member count, and a plain-language
  Private/Public explanation.
RIGHT = `DocumentViewer` for the selected document (file_type-aware). Empty: "Select a material
to preview". Toolbar: open full / download (existing document APIs) + **Ask in chat** →
`/chat/{owner}/{slug}` (optionally deep-linking the doc; at minimum navigate to that space's
chat). On narrow screens (<900px) stack the panes (preview below, or a "Preview" toggle) — don't
force a tiny split.

### 4. Library cards → Space page
`LibrarySubjectCard.vue`: change the stretched-link target from the chat URL to
`/space/{owner_username}/{slug}`. Keep the `#actions` slot behavior. (Community cards without a
resolvable owner handle: fall back to the existing chat link and note it — but every subject now
carries `owner_username`/`owner`, so this should be universal.)

## Verification
`npm run build` + `npm run test:unit` green; Vitest: space resolution (owner+slug match; private
no-access → lock; unknown → 404), Materials tab renders uploader chips from `uploaded_by`,
Activity tab renders sentences for owner vs lock for non-member, action visibility by role. Manual
(golden path, PRODUCT §5): open a space you own from the Library → see materials with your chip,
Activity feed populated, member stack; upload via the modal → row appears with status chip →
completes; Invite opens the manager; click a PDF → preview on the right; "Open chat"/"Study"
navigate correctly; open a *public* space you don't own as a second account → can preview shared
docs, Activity shows the lock. Both themes (DESIGN §13) incl. the viewer well.

## Definition of done
`/space/:owner/:subjectSlug` split-screen page (header + member stack + role-aware actions;
Materials with uploader attribution + preview; Activity feed with membership gating; About);
Library cards open it; reuses UploadModal/DocumentViewer/MaterialTree/InviteManagerModal (no
forks); builds/tests green. Commit to `feat/space-page`; no merge; no push.

## Final report
The Space page component tree; how you resolved spaces + gated actions by role; how the Activity
lock is handled for community viewers; the `formatActivity` source (Session 2's or your local
copy — flag for dedup); the LibrarySubjectCard link change (Session 5 relies on it); any
CONTRACTS gaps you hit in Wave-1 APIs (report precisely); deferred items for Session 6.
