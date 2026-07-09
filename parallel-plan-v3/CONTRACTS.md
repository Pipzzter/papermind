# CONTRACTS — exact shapes for everything new or changed (v3)

Parallel sessions build against these without coordinating. If reality forces a deviation, the
deviating session updates THIS file on its branch and flags it loudly in its final report.
Owner of each contract is noted; other sessions consume. All paths are under
`settings.api_v1_prefix` (`/api/v1`). Error bodies are FastAPI `{"detail": "<string>"}`.
Anything not listed here is unchanged.

---

## C1. Schema / migration (Session 0 — the ONLY migration of v3)

One Alembic revision chaining from head **`c9e2a7f4b1d8`**, message
`add profiles, subject invites, activity events`:

- `users.github_url` — `VARCHAR(255)`, nullable.
- `users.bio` — `VARCHAR(500)`, nullable.
- **`subject_invites`** table:
  - `id` Integer PK; `subject_id` Integer FK `subjects.id` `ondelete=CASCADE`, not null, index;
  - `token` `VARCHAR(64)`, not null, **unique index** `ix_subject_invites_token`;
  - `created_by_user_id` Integer FK `users.id` `ondelete=SET NULL`, nullable;
  - `created_at` DateTime(tz) not null server now; `expires_at` DateTime(tz) nullable;
  - `max_uses` Integer nullable; `use_count` Integer not null default 0;
  - `revoked_at` DateTime(tz) nullable.
- **`activity_events`** table:
  - `id` Integer PK; `subject_id` Integer FK `subjects.id` `ondelete=CASCADE`, not null;
  - `actor_user_id` Integer FK `users.id` `ondelete=SET NULL`, nullable;
  - `event_type` `VARCHAR(40)` not null; `payload` JSONB not null server_default `'{}'`;
  - `created_at` DateTime(tz) not null server now;
  - composite index `ix_activity_events_subject_created (subject_id, created_at DESC)`.

Model files: `backend/app/models/subject_invite.py` (`SubjectInvite`),
`backend/app/models/activity_event.py` (`ActivityEvent`), edits to `user.py`; all re-exported in
`models/__init__.py` so `Base.metadata.create_all` covers them in tests. Session 0 also adds
`backend/app/services/activity.py`:

```python
async def record_activity(session, *, subject_id: int, actor_user_id: int | None,
                          event_type: str, payload: dict | None = None) -> None
```
Best-effort: catches and logs its own exceptions; never raises into the caller; does NOT
commit (joins the caller's transaction). Event-type constants live on the model
(`ActivityEvent.TYPES` frozenset, values in C5).

## C2. Invites API (Session 1; model from C1)

New router `backend/app/api/v1/routers/invites.py`, mounted at `""` (like documents/folders),
registered in `routers/__init__.py`. Schemas in `backend/app/schemas/invite.py`.

- `POST /subjects/{subject_id}/invites` — **owner only** (`require_subject_owner`).
  Request `InviteCreate { expires_in_days: int | None = 7 (ge=1, le=365; null = never),
  max_uses: int | None = None (ge=1, le=10000) }`.
  `201` → `InviteResponse { id, token, url, created_at, expires_at, max_uses, use_count,
  revoked_at, is_active }` where `url = f"{settings.frontend_base_url.rstrip('/')}/join/{token}"`
  and `is_active` is computed (not revoked, not expired, uses remaining).
- `GET /subjects/{subject_id}/invites` — owner only → `list[InviteResponse]`, newest first,
  **active invites only** (revoked/expired/exhausted omitted).
- `DELETE /subjects/{subject_id}/invites/{invite_id}` — owner only, sets `revoked_at`, `204`
  (idempotent; 404 if the invite belongs to another subject).
- `GET /invites/{token}` — **no auth** (public preview; rate limit 30/min). `200` →
  `InvitePreview { subject_name: str, owner: UserRef | None, member_count: int,
  valid: bool, reason: 'expired'|'revoked'|'exhausted'|null, already_member: bool }`.
  `already_member` is false for guests (endpoint accepts optional auth: if a valid Bearer token
  is present, compute it — implement via an optional-user dependency, do not 401 on absent/bad
  token). Unknown token → **404** (don't distinguish never-existed from deleted).
- `POST /invites/{token}/accept` — auth required (rate limit 10/min). Validations in order:
  404 unknown; 410 `"This invite link is no longer active"` for revoked/expired/exhausted.
  Owner accepting own link → `200 {already_member: true, ...}` without changes. Existing member
  → same. Else insert `subject_members` row + `use_count += 1` (guard the max-uses race:
  `UPDATE ... SET use_count = use_count + 1 WHERE id = :id AND (max_uses IS NULL OR use_count
  < max_uses)` and treat 0 rows as 410) + `record_activity(event_type="member_joined",
  payload={"via": "invite"})`. `200` → `InviteAcceptResponse { subject_id: int,
  owner_username: str | None, slug: str, name: str, already_member: bool }`.

Frontend (Session 1): `invitesApi` in `services.ts` (`create`, `list`, `revoke`, `preview`,
`accept`); TS types `InviteInfo`, `InvitePreview`, `InviteAcceptResponse` in `types/index.ts`;
`InviteManagerModal.vue` (per owned space: create with expiry/max-uses options, list active,
copy via `CopyField`, revoke with confirm) mounted from `SubjectMembers.vue`; `JoinPage.vue`
at route `/join/:token` (`meta: { open: true, title: 'Join a space' }`).

## C3. Profiles API (Session 2; columns from C1)

- **`UserRef`** (new, `backend/app/schemas/user.py`):
  `{ id: int, username: str | None, full_name: str | None, avatar_url: str | None }` — the ONLY
  user shape on shared surfaces (D5). TS mirror `UserRef` in `types/index.ts` (Session 0 adds
  the TS type so Wave-1 sessions can build against it).
- `PATCH /users/me` — auth. Request `UserProfileUpdate { full_name?: str | None (≤255, strip),
  bio?: str | None (≤500), github_url?: str | None }` (all optional; explicit `null`/`""`
  clears). GitHub normalization per D4 in `backend/app/services/username.py` or new
  `services/profile.py`: accept `https://github.com/<handle>[/…]` or bare `<handle>`
  (`^[a-zA-Z0-9-]{1,39}$`) → store `https://github.com/<handle>`; else 422
  `"Enter a GitHub profile URL or username"`. `200` → `UserProfile`.
- `UserProfile` gains `bio: str | None`, `github_url: str | None` (additive; `/users/me`
  consumers unaffected). TS `User` gains the same.
- `GET /users/{username}` — auth required. Resolves case-insensitively on the normalized
  handle; 404 unknown. `200` → `PublicProfile { username: str, full_name: str | None,
  avatar_url: str | None, bio: str | None, github_url: str | None, created_at: str,
  stats: { public_spaces: int, shared_documents: int }, spaces: list[SubjectResponse] }` where
  `spaces` = the user's **owned `is_global`** subjects (same shape as `/subjects/public` rows,
  computed for the caller), and `shared_documents` counts their `is_global=true` docs inside
  `is_global=true` subjects. Route ordering: declare AFTER the static `/users/...` routes;
  guard against reserved handles (404). Session 2 verifies `me`, `u`, `space`, `join` are in
  the backend reserved set (add if missing).
- `GET /subjects/by-owner/{username}/{slug}` — auth required. Owner-scoped **Space resolver**
  for the Space page (Session 4 consumes; replaces client-side owner+slug matching). Owner by
  normalized handle (404 unknown), subject by `(owner_id, slug)` (404 none). Accessible
  (owner OR member OR `is_global`) → `200` `SubjectResponse` (same shape as `/subjects/` rows,
  computed per-caller via a shared `build_subject_response(session, subject, caller)` helper —
  factor it so `/subjects/`, `/subjects/public`, the public-profile `spaces`, and this endpoint
  don't duplicate the count subqueries). Exists but not accessible → **403** "This space is
  private" (distinct from 404 so the Space page shows the invite/lock card vs not-found; a minor,
  accepted existence signal to a caller who already holds the exact owner+slug URL — flip both to
  404 if strict privacy is preferred). Lives in `subjects.py`; the 4-segment literal `by-owner`
  path has no collision with `/subjects/{slug}` or `/subjects/{subject_id}/...`. Frontend
  `subjectsApi.getByOwnerSlug(username, slug): Promise<Subject>`.
- `GET /subjects/{subject_id}/members/summary` — any user with subject access
  (`require_subject_access`) → `MemberSummary { count: int, members: list[UserRef] }` (owner
  first, then up to 11 members). The existing owner-only `GET .../members` (email-bearing)
  is unchanged.

## C4. Attribution (Session 2 backend; consumed by Sessions 3/4/5)

- `DocumentResponse` gains `uploaded_by: UserRef | None` — joined from `documents.owner_id`
  (D5). Populated in ALL document listings and single-document responses (efficient: one
  joined query in the list endpoint, no N+1). TS `DocumentInfo` gains the field.
- `SubjectResponse` gains `owner: UserRef | None` (alongside the existing `owner_username`,
  which stays for compatibility). Both `/subjects/` and `/subjects/public` populate it (join on
  the already-fetched owner — extend the existing username join to select the extra columns).
  TS `Subject` gains `owner?: UserRef | null`.
- Session 2 verifies the upload endpoint sets `owner_id = current_user.id` (uploader, not space
  owner) and adds a regression test for a member upload.

## C5. Activity API (Session 2; table from C1)

Event-type registry (exact strings; payload keys per type):
`space_created {}` · `space_renamed {from: str, to: str}` · `space_published {}` ·
`space_unpublished {}` · `document_uploaded {document_id: int, filename: str}` ·
`document_deleted {filename: str}` · `member_joined {via: 'invite'|'subscribe'|'added'}` ·
`member_removed {}` · `member_left {}`. For member events the **subject** of the event is in
`payload.user` (`UserRef`-shaped dict) when the actor differs (owner adds/removes someone);
otherwise the actor IS the subject.

- Recording sites (Session 2, in existing routers): subject create/rename/publish/unpublish/
  subscribe/unsubscribe/member add/remove (`subjects.py`), document upload success + delete
  (`documents.py`). Session 1 records invite-joins only (its own router). All via C1's
  `record_activity` — never fail the mutation.
- `GET /subjects/{subject_id}/activity?limit=50` — **owner or explicit member only** (a
  community browser of a public space gets **403** `"Join this space to see its activity"`;
  implement as: subject access AND (owner OR member row)). `limit` 1..200. `200` →
  `list[ActivityEventResponse { id: int, event_type: str, actor: UserRef | None,
  payload: dict, created_at: str }]`, newest first. Schemas in `backend/app/schemas/activity.py`.
- Frontend: `subjectsApi.activity(subjectId, limit?)`; TS `ActivityEventInfo`. Rendering (S4):
  human sentences per type — e.g. `document_uploaded` → "**{actor}** added **{filename}**";
  unknown types render as "did something" (forward-compatible).

## C6. Frontend primitives & shell (Session 0 — others consume)

- `frontend/src/components/ui/UserChip.vue` — per DESIGN §7 (props `{user, size?, link?,
  subtitle?}`; RouterLink to `/u/:username` when linkable).
- `frontend/src/components/ui/CopyField.vue` — props `{ value: string, label?: string }`;
  readonly input + copy button; `useToast().success('Copied')`; falls back to
  `document.execCommand('copy')` when `navigator.clipboard` is unavailable (non-HTTPS LAN).
- `frontend/src/components/ui/SplitPane.vue` — props `{ storageKey: string, min?: number (pct,
  default 25), max?: number (default 65), initial?: number (default 42) }`, slots `#left`/
  `#right`; divider with mouse/touch/keyboard resize; persists pct to
  `localStorage[storageKey]`. (Modeled on ChatPage's inline divider; chat is NOT refactored.)
- `frontend/src/composables/useTheme.ts` — `{ theme: Ref<'light'|'dark'|'system'>,
  resolved: ComputedRef<'light'|'dark'>, setTheme(t) }` per DESIGN §2; singleton module state.
- `frontend/src/components/ui/ThemeToggle.vue` — icon button cycling light→dark→system (title
  shows current), used in `AppHeader`.
- `AppHeader.vue` v2 — adds nav links (Home `/`, Library `/library`, Chat `/chat`, Study
  `/study`), `ThemeToggle`, and props `{ compact?: boolean }` + slot `#context` (DESIGN §8.6).
  Non-compact behavior on existing pages otherwise unchanged.
- Router: `meta.open: boolean` support in the guard per D7 — open routes skip BOTH the
  guest→login and the authed→home bounces (username gate still applies to authed users, except
  it must allow `/join/*` so an invited new user can accept before choosing a handle? **No** —
  keep the gate: they pick a username first, then land back on `/join/:token` via the gate's
  existing `?redirect` handling. Session 1 must verify this round-trip works and fix redirect
  propagation if needed).
- `BrandMark.vue` v2 + `favicon.svg` + fonts + main.css per DESIGN §2/§3/§11.
- `.skeleton` utility class (DESIGN §9).

## C7. New routes (frontend `router/index.ts`, by owner)

| Route | Name | Meta | Owner |
|---|---|---|---|
| `/` (unchanged path) | `home` | `{ open: true, title: 'Home' }` | S0 flips meta; S3 guest view; S5 authed view |
| `/join/:token` | `join` | `{ open: true, title: 'Join a space' }` | Session 1 |
| `/u/:username` | `user-profile` | `{ title: 'Profile' }` (authed) | Session 2 |
| `/space/:owner/:subjectSlug` | `space` | `{ title: 'Space' }` (authed) | Session 4 |

`/profile` route title becomes `'Account'` (Session 2). No other route changes. (`/login`,
`/register` keep `public: true` and the authed bounce.)

## C8. `types/index.ts` + `services.ts` additions (per-session commented regions)

- Session 0: `UserRef`; `// --- v3 theme/shell (S0) ---` region if any helper types needed.
- Session 1: `InviteInfo`, `InvitePreview`, `InviteAcceptResponse`; `invitesApi`.
- Session 2: `User.bio/github_url`, `PublicProfile`, `ActivityEventInfo`, `MemberSummary`,
  `DocumentInfo.uploaded_by`, `Subject.owner`; `usersApi.updateProfile/getPublicProfile`,
  `subjectsApi.activity/membersSummary`.
- Sessions 3/4/5: no new API types (consume only).

## C9. Copy & terminology touchpoints

The invite/profile/activity features introduce new user-facing strings — use these canonical
phrasings: "Invite link", "Anyone with this link can join", "Link expires in N days", "Revoke
link", "Joined via invite", "Public profile", "Shared materials", "Recent activity",
"Added by {name}". Spaces terminology rules from v2 still apply (say "Space", never "Subject").

## C10. Explicitly unchanged (do not touch)

SSE protocol and chat endpoints; retriever/visibility internals (`visible_document_ids`,
`require_document_fetch_access`); study endpoints; folders; JWT shape; rate-limit constants
(new endpoints: preview 30/min, accept 10/min, invite create 30/min via existing default);
`subject_members` schema (no role column); upload validation/limits; ingestion pipeline;
Alembic policy (S0 only); no new Python deps (invites/profiles need none) and the only new
frontend deps are the three `@fontsource-variable/*` packages (Session 0).
