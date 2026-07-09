# Session 1 — Invite links & join flow ("group-only knowledge")

You are working on **PaperMind** at `C:\Users\pipoj\PycharmProjects\papermind`. Work
**autonomously to completion**; absolute Windows paths. Read `parallel-plan-v3/DECISIONS.md`
(esp. D3, D5, D9), `parallel-plan-v3/CONTRACTS.md` (C1, C2, C5, C6, C7, C8, C9),
`parallel-plan-v3/DESIGN.md` (§4 buttons, §5 surfaces, §9 feedback, §10 contrast), and
`parallel-plan/TESTING.md` first.

> **Precondition:** Session 0 is merged to `main`. You depend on: the `SubjectInvite` model +
> `record_activity` service + `activity_events` table (C1); the `UserRef` schema/type (C3/C6);
> `CopyField.vue`, `AppModal`/`ConfirmModal`/`FormField`, `useToast`; router `meta.open` support
> (C6). If `SubjectInvite`, `record_activity`, or `meta.open` are missing from `main`, STOP and
> report. **No migrations** — invites/activity tables already exist.

## Setup
```powershell
git -C C:\Users\pipoj\PycharmProjects\papermind worktree add C:\Users\pipoj\PycharmProjects\papermind-wt-invites -b feat/invite-links main
```
Work exclusively in the `-wt-invites` worktree.

## Verified facts (trust; grep by symbol)

- Membership lives in `backend\app\models\subject_member.py` `SubjectMember` (composite PK
  `subject_id,user_id`, both FK CASCADE; no role column). "Subscribe to a public space" already
  inserts a member row — invites reuse the SAME table (a private-space member).
- Access helpers in `backend\app\services\access.py`: `require_subject_owner(session, subject_id,
  user)` (403), `subject_accessible(...)`, `is_subject_member(...)` (grep for the exact names).
  Owner is `subjects.owner_id`; owner is NOT a member row.
- Routers are assembled in `backend\app\api\v1\routers\__init__.py` (`api_router.include_router`
  per module; documents/folders mounted at prefix `""`). Auth dep: `CurrentUser` from
  `backend\app\api\deps.py` (`get_current_user`). Rate-limit constants in
  `backend\app\core\ratelimit.py` (`limiter`, `LOGIN_RATE_LIMIT` etc.); apply with the existing
  decorator pattern used in `routers\auth.py`.
- `settings.frontend_base_url` exists (used by `services\email.py` for reset links) — build the
  invite `url` from it. `settings.api_v1_prefix` = `/api/v1`.
- Subject slug is per-owner (`uq_subjects_owner_slug`); the owner handle is `users.username`.
  A join redirect target is `/space/{owner_username}/{slug}` (the Space page lands in Wave 2;
  until then that URL 404s gracefully — acceptable, note it; the accept RESPONSE carries the
  parts so the frontend can also fall back to `/chat/{owner}/{slug}` which exists today).
- Frontend: `frontend\src\api\client.ts` (`api` instance; `ApiError{status}`; token auto-attach;
  `post/get/delete`), `frontend\src\api\services.ts` (endpoint groups; add `invitesApi` in a
  commented region), `frontend\src\types\index.ts` (add types in a commented region),
  `frontend\src\router\index.ts` (add `/join/:token`). Optional-auth preview: the client always
  attaches the token when present — the backend must treat a missing/invalid token as "guest",
  not 401 (use an optional-user dependency, see below).
- `frontend\src\components\profile\SubjectMembers.vue` is the per-owned-space row on the Account
  page (list/add/remove members by email; launches `SubjectSettingsModal`). Mount the invite
  manager from here. `ProfilePage.vue` renders `SubjectMembers` per owned space.

## File ownership
**Backend:** new `backend\app\api\v1\routers\invites.py`, `backend\app\schemas\invite.py`,
`backend\app\services\invite.py` (token mint/validate/accept logic), one line in
`routers\__init__.py` (register the router), new `backend\tests\api\v1\routers\test_invites.py`
(+ service test if you split logic). **Do NOT** touch other routers, access.py internals, or
`record_activity` (call it, don't edit it).
**Frontend:** new `frontend\src\pages\JoinPage.vue`, new
`frontend\src\components\profile\InviteManagerModal.vue`, edits to `SubjectMembers.vue` (add an
"Invite link" button that opens the modal), the `invitesApi` region of `services.ts`, the
invites region of `types\index.ts`, the `/join/:token` route in `router\index.ts`. New Vitest
specs for `InviteManagerModal` + `JoinPage` (mount + key states).

## Tasks

### 1. Backend invite lifecycle (CONTRACTS C2)
- `services\invite.py`: `create_invite(session, subject, user, expires_in_days, max_uses) ->
  SubjectInvite` (`token = secrets.token_urlsafe(24)`; retry once on unique collision);
  `active_invites(session, subject_id)`; `revoke_invite(...)`; `preview(session, token, user|None)`
  → data for `InvitePreview`; `accept_invite(session, token, user) -> SubjectInvite/result`
  with the **atomic max-uses guard** (conditional `UPDATE ... use_count = use_count + 1 WHERE id
  AND (max_uses IS NULL OR use_count < max_uses)`; 0 rows → treat as exhausted/410). Compute
  `is_active` = not revoked AND (no expiry OR future) AND (no cap OR uses remaining).
- `routers\invites.py`: the five endpoints in C2 with exact paths/verbs/auth/limits. Owner
  endpoints use `require_subject_owner`. `GET /invites/{token}` + accept live at the top level
  (not under `/subjects`). Public preview must accept optional auth — add an
  `OptionalCurrentUser` dependency (decode token if present/valid, else `None`; never 401).
  On accept success for a NEW membership, call `record_activity(subject_id=..., actor_user_id=
  user.id, event_type="member_joined", payload={"via": "invite"})` in the same transaction,
  then commit.
- `schemas\invite.py`: `InviteCreate`, `InviteResponse`, `InvitePreview`, `InviteAcceptResponse`
  exactly per C2 (build `url` in the response using `settings.frontend_base_url`).
- Register the router in `routers\__init__.py`.
- Tests (Postgres-backed, `api_client` fixture): owner mints a link (201, url shape); non-owner
  mint → 403; list omits revoked/expired/exhausted; revoke → 204 then preview shows
  `valid:false reason:"revoked"`; unknown token → 404 (preview + accept); guest preview
  (no auth) works and `already_member:false`; accept as a fresh user joins (member row exists,
  `use_count`==1, activity row written); accept again → `already_member:true`, no double count;
  owner accepting own link → `already_member:true`; max_uses=1 second accept → 410; expired
  link → 410 on accept. Use a helper to fabricate an expired/limited invite via the service.

### 2. Frontend invite manager (owner side)
- `invitesApi` in `services.ts`: `create(subjectId, {expires_in_days, max_uses})`,
  `list(subjectId)`, `revoke(subjectId, inviteId)`, `preview(token)`, `accept(token)`. TS types
  `InviteInfo`, `InvitePreview`, `InviteAcceptResponse` per C2/C8.
- `InviteManagerModal.vue` (on `AppModal`): a "Create invite link" section (expiry select
  1/7/30 days/Never default 7; optional max-uses number) → on create, show the new link in a
  `CopyField`; a list of active links (created date, expiry, uses/`max_uses`, `CopyField`,
  Revoke via `ConfirmModal`). Empty state: "No active invite links." Copy strings per C9. Errors
  → toast. DESIGN §4/§5/§10 styling; both themes.
- `SubjectMembers.vue`: add an **Invite link** button (icon + label) opening the modal for that
  space (owner-only rows — this component already renders only owned spaces).

### 3. Join page (invitee side)
- Route `/join/:token` name `join` `meta { open: true, title: 'Join a space' }`.
- `JoinPage.vue`: on mount call `invitesApi.preview(token)`. Render a centered brand card
  (AuthShell-like but works logged-in too). Copy: "**{owner}** invited you to join
  **{space}**", member count, never documents.
  - Invalid/expired/revoked/exhausted → error card + "Ask for a new link" + link Home.
  - Guest (`!auth.isAuthenticated`) → "Sign in to join" / "Create account" buttons carrying
    `?redirect=/join/{token}`.
  - Authed + not member → **Join space** (btn-primary) → `accept` → toast "You've joined
    {space}" → `router.replace` to `/space/{owner_username}/{slug}` (from the accept response;
    if you want a guaranteed-existing target this wave, `/chat/{owner_username}/{slug}` also
    works — pick `/space/...` per D8 and note the Wave-2 dependency).
  - Authed + already member → "You're already in this space" + Open space button.
- After a guest logs in, the `?redirect` round-trips back here (verify the login/register
  redirect handling already honors `?redirect`; the username gate also carries `?redirect`, so
  a brand-new Google user: login → choose-username → back to `/join/:token`). **Test this
  round-trip mentally and fix redirect propagation only inside your owned files**; if the gate
  drops the redirect, report it (Session 0 owns the gate) rather than editing it.

## Verification
Backend `pytest` green (new invites tests). Frontend `npm run build` + `npm run test:unit`
green; Vitest for `InviteManagerModal` (create shows CopyField, revoke confirm) and `JoinPage`
(guest vs authed vs already-member vs invalid states, mocking `invitesApi`). Manual if feasible
(two accounts): owner mints link → second account opens `/join/:token` → joins → member appears
in the owner's member list; revoke → the link 410s. Both themes on the modal + join page.

## Definition of done
Full invite lifecycle backend (create/list/revoke/preview/accept, expiry+max-uses+revocation,
atomic guard, member_joined activity); owner `InviteManagerModal` from `SubjectMembers`;
`/join/:token` page with all states + guest round-trip; builds/tests green. Commit to
`feat/invite-links`; no merge; no push.

## Final report
The `invitesApi`/types regions (Session 2 merges alongside its own region — note the block
boundaries), the router line added, exact endpoint behaviors vs C2, any deviation (update
CONTRACTS in-branch), the join redirect target chosen and its Wave-2 dependency, and anything
deferred to Session 6.
