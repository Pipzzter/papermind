# 01 — Backend: space discovery, search, sort, member avatars

**Wave 0 · Agent A · backend only.** No frontend file may be touched by this task.

## Why

The new Home and Library pages need three things the API cannot express today:
sorting by *time* (the schema has no "when did this space last change" and no "when did I join"),
**search**, and **member avatars without an N+1** (`SubjectResponse` has `member_count` but no members;
`GET /subjects/{id}/members` is owner-only and drops `avatar_url`).

## Files you own

```
C:\Users\pipoj\PycharmProjects\papermind\backend\alembic\versions\<new>.py
C:\Users\pipoj\PycharmProjects\papermind\backend\app\models\subject_member.py
C:\Users\pipoj\PycharmProjects\papermind\backend\app\schemas\subject.py
C:\Users\pipoj\PycharmProjects\papermind\backend\app\api\v1\routers\subjects.py
C:\Users\pipoj\PycharmProjects\papermind\backend\app\api\v1\routers\documents.py   (only the dpi param, §5)
C:\Users\pipoj\PycharmProjects\papermind\backend\tests\api\v1\routers\test_subjects*.py
C:\Users\pipoj\PycharmProjects\papermind\backend\tests\... (any new test file)
```

## 1. Migration + model

Add to `subject_members`:

```python
created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
```

Alembic revision: `down_revision` = current head (find it — `a7d2f3e9c1b4` /
`f7c2e9a1b4d3` era; verify with `alembic heads` or by reading the chain). Backfill is not
needed beyond the server default. Include a working `downgrade()`.

Do **not** add `updated_at` to `subjects` — `last_activity_at` is derived (§2) so there is no
write path to keep in sync.

## 2. `SubjectResponse` — three new fields

Frozen shape (ORCHESTRATOR C3):

```python
last_activity_at: datetime      # required
joined_at: datetime | None      # caller's subject_members.created_at, else None
members: list[UserRef]          # owner first, then up to 5 members
relation: Literal['owner','member','none']
```

`last_activity_at = max(subjects.created_at, MAX(activity_events.created_at), MAX(documents.uploaded_at))`.

Compute all of it inside the existing `build_subject_responses()` helper
(`subjects.py:113`) so every caller — `/subjects/`, `/subjects/public`, `by-owner/...`,
and `GET /users/{username}` — gets the new fields for free.

**It must stay O(1) queries for the whole batch.** The helper already does one grouped query;
add grouped aggregates in the same style:

- one `GROUP BY subject_id` query over `activity_events` for `MAX(created_at)`
- one `GROUP BY subject_id` query over `documents` for `MAX(uploaded_at)`
- one query joining `subject_members → users` for the member preview, windowed or
  fetched-then-trimmed in Python to 5 per subject (a plain `ORDER BY subject_id, user_id`
  fetch + Python `itertools.groupby` is fine and clearer than a window function here)
- `joined_at` / `relation` from the caller's own `subject_members` rows (already loaded or
  one extra `WHERE user_id = :me AND subject_id IN (...)` query)

`relation`: `'owner'` if `is_owner`, else `'member'` if the caller has a `subject_members` row,
else `'none'`. Keep `is_subscribed` as-is for back-compat.

Members preview must expose `UserRef` (id, username, full_name, avatar_url) — **never** email.

## 3. `GET /subjects/` — filters + sort

```
q          str | None    case-insensitive ILIKE over name and description
sort       recent | joined | name | newest        (default: recent)
visibility all | public | private                 (default: all)
relation   all | owner | member                   (default: all)
```

- `recent` → `last_activity_at DESC`
- `joined` → `COALESCE(subject_members.created_at, subjects.created_at) DESC`
- `newest` → `subjects.created_at DESC`
- `name` → `subjects.name ASC` (current behaviour)

Sorting on `last_activity_at` must happen **in SQL**, not by re-sorting the built responses,
so it stays correct once pagination lands. If that forces the derived-max subqueries into the
main statement, do that — a correlated subquery per sort key is acceptable here and there is
prior art at `chat.py:208`.

Unknown enum values → 422 via `Literal` types on `Query(...)`, not silent fallback.

## 4. `GET /subjects/public` — discovery

```
q            str | None
sort         newest | active | members | documents | name    (default: newest)
limit        int  1..100    (default 30)
offset       int  >=0       (default 0)
exclude_mine bool           (default true)
```

- `newest` → `subjects.created_at DESC` (the user explicitly wants "each new public space on top")
- `active` → `last_activity_at DESC`
- `members` → `member_count DESC`
- `documents` → `document_count DESC`

`exclude_mine=true` drops any space the caller **owns or is a member of** — the Library is a
discovery surface and an already-joined space there is noise.

Response shape changes to:

```python
class PublicSubjectListResponse(BaseModel):
    subjects: list[SubjectResponse]
    total: int        # total matching BEFORE limit/offset
    has_more: bool
```

`total` comes from a `COUNT(*)` over the same filtered set. This endpoint currently returns
every global subject unbounded — that is the bug the limit fixes.

`GET /subjects/` keeps its existing `SubjectListResponse` shape (`{subjects}`) — it is
naturally bounded by how many spaces one user is in.

## 5. Page-image DPI (small, for the PDF zoom work in 07)

`GET /documents/{id}/pages/{n}/image` gains an optional `dpi: int = Query(200, ge=96, le=400)`
forwarded to `PdfRenderer(dpi=dpi)`. Default 200 keeps every existing caller byte-identical.
Nothing else in the document router changes.

## 6. Tests

Extend `backend/tests/api/v1/routers/test_subjects.py` (create `test_subjects_discovery.py`
if the file gets unwieldy):

- `last_activity_at` reflects a newly uploaded document and a newly emitted activity event,
  and falls back to `created_at` for an empty space
- `joined_at` is set for a member, `None` for the owner, and `relation` is right in all three cases
- `members` puts the owner first, caps at 5, and never leaks an email
- `?q=` matches name and description, case-insensitively, and escapes `%`/`_`
- each `sort` value orders as documented (build 3 spaces with controlled timestamps)
- `/subjects/public?exclude_mine=true` hides owned and joined spaces; `false` shows them
- `limit`/`offset` paginate and `total`/`has_more` are correct
- `dpi` clamps: 95 and 401 are 422

Run `python -m pytest -q` from `backend/` and leave it green.

## Report back

The final `SubjectResponse` JSON for one space (real example), the exact query-param signatures,
and the new alembic revision id.
