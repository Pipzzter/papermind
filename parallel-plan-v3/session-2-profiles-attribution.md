# Session 2 — Profiles, attribution & activity feed

You are working on **PaperMind** at `C:\Users\pipoj\PycharmProjects\papermind`. Work
**autonomously to completion**; absolute Windows paths. Read `parallel-plan-v3/DECISIONS.md`
(esp. D4, D5, D9), `parallel-plan-v3/CONTRACTS.md` (C1, C3, C4, C5, C7, C8, C9),
`parallel-plan-v3/DESIGN.md` (§5 surfaces, §6 chips, §7 identity primitives, §10 contrast),
`parallel-plan-v3/PRODUCT.md` (§4.11 profile, §4.12 account), and `parallel-plan/TESTING.md`
first.

> **Precondition:** Session 0 is merged to `main`. You depend on: `users.bio`/`github_url`
> columns, `activity_events` table + `record_activity` service (C1); `UserRef` schema/type,
> `UserChip.vue`, `UserAvatar`, `AppHeader` v2, `AppModal`/`FormField`/`useToast` (C6). If the
> columns, `activity_events`, or `record_activity` are missing from `main`, STOP and report.
> **No migrations.**

## Setup
```powershell
git -C C:\Users\pipoj\PycharmProjects\papermind worktree add C:\Users\pipoj\PycharmProjects\papermind-wt-profiles -b feat/profiles-attribution main
```
Work exclusively in the `-wt-profiles` worktree.

## Verified facts (trust; grep by symbol)

- `backend\app\schemas\user.py`: `UserProfile` (returned by `GET /users/me`) has `id, email,
  full_name, username, avatar_url, has_gemini_key, is_admin`. `UserSummary` (`id, email,
  full_name`) is the email-bearing member shape — keep it owner-only. Add `UserRef` was done by
  Session 0 in this file OR in a shared module (grep `class UserRef`); if only the TS side
  exists, add the Pydantic `UserRef` here.
- `backend\app\api\v1\routers\user.py` (prefix `/users`): `GET /me`, `GET /username-available`,
  `PUT /me/username`, gemini-key PUT/GET/DELETE, `GET /` (admin). Username validation/reserved
  set in `backend\app\services\username.py` (grep `RESERVED` or `reserved`); mirror file
  `frontend\src\utils\username.ts` has `RESERVED_USERNAMES`.
- `backend\app\api\v1\routers\subjects.py`: `list_subjects` and `list_public_subjects` already
  JOIN the owner to select `owner_username`; extend those SAME joins to also select owner
  `full_name, avatar_url, id` and build `owner: UserRef`. `SubjectResponse` in
  `backend\app\schemas\subject.py`. Mutation sites to instrument with activity: create (POST),
  rename/publish/unpublish (PATCH updates name/`is_global`), subscribe/unsubscribe, member
  add/remove.
- `backend\app\api\v1\routers\documents.py`: upload sets the document row — verify it sets
  `owner_id = current_user.id` (the UPLOADER). `list_documents` (GET
  `/subjects/{id}/documents`) and single-doc responses build `DocumentResponse` in
  `backend\app\schemas\document.py`. `documents.owner_id` FK → users (SET NULL). Delete endpoint
  is owner-only.
- `backend\app\models\activity_event.py` `ActivityEvent.TYPES` (from Session 0) holds the exact
  event strings (C5). `record_activity(session, *, subject_id, actor_user_id, event_type,
  payload)` is best-effort and does not commit.
- Frontend: `frontend\src\pages\ProfilePage.vue` (Account: UserAvatar + name/email + username
  edit + Gemini key set/reveal/remove + owned spaces via `SubjectMembers`). `usersApi` +
  `subjectsApi` in `services.ts`. `UserChip.vue` links to `/u/:username`. Router title for
  `/profile` currently `'Profile'`.

## File ownership
**Backend:** `backend\app\api\v1\routers\user.py` (add `PATCH /me`, `GET /{username}`),
`backend\app\api\v1\routers\subjects.py` (add `owner` to responses, activity recording, the
members-summary + activity endpoints), `backend\app\api\v1\routers\documents.py` (add
`uploaded_by`, verify uploader owner_id, activity on upload/delete), `backend\app\schemas\
{user,subject,document,activity}.py`, new `backend\app\services\profile.py` (GitHub
normalization) if you don't fold it into `username.py`, matching tests. **Do NOT** touch
`invites.py`/`invite` schemas (Session 1), chat, study, folders, or access.py internals beyond
adding a read helper if needed.
**Frontend:** new `frontend\src\pages\UserProfilePage.vue`, edits to `ProfilePage.vue` (bio +
GitHub fields; "View public profile" link; title→Account), `components\layout\UserMenu.vue`
(add "Your profile" → `/u/{username}`), the profiles/attribution regions of `services.ts` +
`types\index.ts`, the `/u/:username` route + `/profile` title in `router\index.ts`. New Vitest
specs.

## Tasks

### 1. Account profile editing (CONTRACTS C3)
- `PATCH /users/me` accepting `UserProfileUpdate {full_name?, bio?, github_url?}` (all optional;
  `null`/`""` clears). GitHub normalization (D4): full `https://github.com/<handle>[/…]` or bare
  `<handle>` (`^[A-Za-z0-9-]{1,39}$`) → `https://github.com/<handle>`; other host/invalid → 422
  "Enter a GitHub profile URL or username". `UserProfile` gains `bio, github_url`. Tests: valid
  URL, bare handle, clearing, rejection of `https://evil.com/x` and of `bad handle!`.
- Frontend `ProfilePage.vue`: a Profile block with `FormField` bio (textarea, 500-char counter)
  + GitHub URL input (help "shown on your public profile"), Save → `usersApi.updateProfile` →
  toast; a "View public profile →" link to `/u/{username}` (disabled with hint if no username).
  Retitle the page heading/route to **Account**.

### 2. Public profile page (CONTRACTS C3, PRODUCT §4.11)
- `GET /users/{username}` (auth required) → `PublicProfile` per C3 (case-insensitive handle
  match; 404 unknown or reserved). `spaces` = caller-computed rows for the user's owned
  `is_global` subjects (reuse the `list_public_subjects` row builder / a shared helper — do NOT
  duplicate the count subqueries; factor a helper if needed). `stats.public_spaces` = len,
  `stats.shared_documents` = count of their `is_global` docs in `is_global` subjects. Never
  include email/private data. Verify `me`, `u`, `space`, `join` are in the reserved-username set
  (backend `services\username.py` AND `frontend\src\utils\username.ts`) — add if missing.
- `UserProfilePage.vue` at `/u/:username` (PRODUCT §4.11): identity card (large `UserAvatar`,
  Playfair name, @username, bio, GitHub link with `rel="noopener noreferrer nofollow"`
  target=_blank, joined date), stats row, public-spaces cards (reuse `LibrarySubjectCard`,
  linking to the Space page/chat), optional recent shared materials list, empty states, a
  self-view "Edit profile" button → `/profile`. 404 state for unknown handle (render the themed
  not-found or an inline card). DESIGN §7/§10; both themes.
- `UserMenu.vue`: add "Your profile" linking to `/u/{username}` (hidden if no username).

### 3. Attribution on documents & subjects (CONTRACTS C4)
- `DocumentResponse` gains `uploaded_by: UserRef | None` joined from `owner_id` — populate in
  `list_documents` (single joined query, NO N+1) and any single-document response. Verify upload
  sets `owner_id = current_user.id`; add a regression test where a non-owner **member** uploads
  and the response's `uploaded_by` is that member.
- `SubjectResponse` gains `owner: UserRef | None` (keep `owner_username`); populate in both
  `/subjects/` and `/subjects/public` via the existing owner join (extend the selected columns).
- TS: `DocumentInfo.uploaded_by`, `Subject.owner` in `types\index.ts` (attribution region).

### 4. Activity recording + feed (CONTRACTS C5)
- Instrument the mutation sites (subjects.py: create→`space_created`; PATCH→`space_renamed`
  {from,to} and/or `space_published`/`space_unpublished` per what changed; subscribe→
  `member_joined`{via:"subscribe"}; unsubscribe→`member_left`; member add→`member_joined`
  {via:"added", user:UserRef}; member remove→`member_removed`{user:UserRef}. documents.py:
  successful upload→`document_uploaded`{document_id,filename}; delete→`document_deleted`
  {filename}). All via `record_activity` in the same transaction as the mutation, BEFORE its
  commit; never let a recording failure fail the mutation (the service already swallows —
  just don't reorder commits so a raise could escape).
- `GET /subjects/{subject_id}/activity?limit=50` — owner or explicit member only (community
  browser of a public space → 403 "Join this space to see its activity"). Returns
  `list[ActivityEventResponse]` newest-first per C5. Schemas in `schemas\activity.py`.
- `GET /subjects/{subject_id}/members/summary` — any subject-access user → `MemberSummary
  {count, members: UserRef[]}` (owner first, up to 11). (The email-bearing owner-only members
  endpoint is unchanged.)
- Frontend: `subjectsApi.activity(id, limit?)` + `subjectsApi.membersSummary(id)`; TS
  `ActivityEventInfo`, `MemberSummary`, `PublicProfile`. (The Activity **feed UI** is rendered
  by Session 4 on the Space page — you only ship the data layer + types + a tiny render helper
  `formatActivity(event): string` in a shared util if convenient, else leave for S4. Do build
  the endpoints + a couple of API tests: owner sees events, community non-member gets 403,
  ordering newest-first.)

### 5. Owner-scoped Space resolver (CONTRACTS C3)
`GET /subjects/by-owner/{username}/{slug}` (auth) in `subjects.py`, beside the list endpoints so
it reuses the shared row-builder. Session 4's Space page calls it instead of matching owner+slug
client-side. Resolve the owner by normalized username (404 unknown) then the subject by
`(owner_id, slug)` (404 none). If `subject_accessible(subject, caller)` (owner OR member OR
`is_global`) → `200` a `SubjectResponse` built via the SAME `build_subject_response(session,
subject, caller)` helper you factor for the profile/list endpoints (so `owner` UserRef,
`is_owner`, `is_subscribed`, `member_count`, `document_count` are all correct per-caller). If the
subject exists but is NOT accessible → **403** "This space is private" (distinct from 404 so the
Space page distinguishes lock vs not-found). The 4-segment literal `by-owner` path avoids
collision with `/subjects/{slug}` and `/subjects/{subject_id}/...`. Frontend:
`subjectsApi.getByOwnerSlug(username, slug)` in the subjects region (returns `Subject`). Tests:
owner 200, member 200, public-non-member 200, private-non-member 403, unknown user 404, unknown
slug 404.

## Verification
Backend `pytest` green (profile update, public profile, attribution regression, activity
endpoint access + ordering, members-summary, owner-scoped resolver 200/403/404 matrix).
Frontend `npm run build` + `npm run test:unit`
green; Vitest for `UserProfilePage` (identity card, GitHub rel attrs, self vs other, 404) and
the ProfilePage editing block. Manual if feasible: edit bio+GitHub → view `/u/you` → GitHub
opens in a new tab; upload a doc as a member → its row (once S4 lands) will show your chip
(verify via the API response `uploaded_by` now). Both themes on the profile page.

## Definition of done
`PATCH /users/me` (+GitHub normalize), `GET /users/{username}` public profile, the
`GET /subjects/by-owner/{username}/{slug}` Space resolver, `uploaded_by` on docs + `owner` on
subjects, activity recorded at all mutation sites + the feed & members-summary endpoints,
reserved names updated; `/u/:username` page + Account profile block + UserMenu link; builds/tests
green. Commit to `feat/profiles-attribution`; no merge; no push.

## Final report
Your `services.ts`/`types` regions (Session 1 merges alongside — note boundaries), the exact
`PublicProfile`/`ActivityEventResponse`/`MemberSummary` shapes as built vs C3/C5, any deviation
(update CONTRACTS in-branch), confirmation the uploader owner_id is set for member uploads, the
`formatActivity` helper location if you added one (Session 4 consumes it), the resolver's exact
path + 403/404 behavior and `subjectsApi.getByOwnerSlug` signature (Session 4 depends on it), and
anything deferred to Session 6.
