# 02 — Document visibility that tells the truth, and leaving a space

**Wave 0 · Agent B.** Read `00-ORCHESTRATOR.md` first. Fixes the backend half of **#9** and **#7**.
W1-F builds the UI on top of contracts **C2** and **C3**; do not deviate from them.

## Why

> "When i click upload document, it asks me if it should be private or public. but it makes no
> difference if the repo is public. Either delete that functionality or make it better."

The user is *almost* right, and the part they are wrong about is the part that matters.
`documents.is_global` is **not** a no-op — but it is far narrower than its label claims:

- `visible_document_ids` (`access.py:90-126`) returns the `None` sentinel ("no restriction") for
  the space **owner** and every **member**. It only produces a real filter for a non-owner,
  non-member browsing a **public** space.
- In a **private** space it is forced `False` at upload (`documents.py:357`) and everyone who can
  reach the space is owner-or-member — so it is 100% dead there.
- Therefore **"Only me" actually means "me and everyone who ever joins this space."** The current
  UploadModal copy ("Only me", `UploadModal.vue:293-302`) is a lie, and that lie is the bug.
- It is **write-once**: `DocumentMoveRequest` (`schemas/document.py:43-51`) carries only
  `folder_id`, and `move_document` (`documents.py:450-473`) touches only `folder_id`. There is no
  way to change your mind.

And there are **three real leaks** where a non-member of a public space reaches content the flag
is supposed to hide. Those are the reason "make it better" beats "delete it".

> "when i join a space, i want to have option to leave the space as well, or delete it if i am the
> owner you know?"

Both endpoints already exist and are correct. `DELETE /subjects/{id}/subscribe`
(`subjects.py:840-878`) has **zero tests** — `grep -rn "unsubscribe" backend/tests/` returns
nothing. Your job is to prove it works (especially for invite-joined members of *private* spaces,
a path nobody has ever exercised) and to make it impossible to regress.

## Files you own

```
C:\Users\pipoj\PycharmProjects\papermind\backend\app\services\access.py
C:\Users\pipoj\PycharmProjects\papermind\backend\app\api\v1\routers\subjects.py
C:\Users\pipoj\PycharmProjects\papermind\backend\app\api\v1\routers\documents.py
C:\Users\pipoj\PycharmProjects\papermind\backend\app\schemas\document.py
C:\Users\pipoj\PycharmProjects\papermind\backend\app\services\study\scope.py
C:\Users\pipoj\PycharmProjects\papermind\backend\tests\services\test_access.py
C:\Users\pipoj\PycharmProjects\papermind\backend\tests\api\v1\routers\test_subjects*.py
C:\Users\pipoj\PycharmProjects\papermind\backend\tests\api\v1\routers\test_documents*.py
```
**You create no migration** — `documents.is_global` already exists (`models/document.py:77-79`).
You do **not** own `routers/chat.py` (W0-C) or `routers/study.py` (W0-A); §2 tells you how to hand
off the one line each of them needs.

## 1. Make visibility editable — contract C2

Rename `DocumentMoveRequest` → `DocumentUpdateRequest` in `schemas/document.py:43-51` and add
`is_global`:

```python
class DocumentUpdateRequest(BaseModel):
    folder_id: Optional[int] = None
    is_global: Optional[bool] = None
```

Then rewrite `PATCH /documents/{document_id}` (`documents.py:450-473`):

- Use `body.model_fields_set` to tell "field absent" from "explicit null". This matters:
  `folder_id: null` legitimately means **move to space root** and must keep working, while an
  absent `folder_id` must leave the document where it is. Getting this wrong silently unfiles
  every document the UI ever PATCHes.
- `folder_id` branch: unchanged behaviour and unchanged permission (`require_document_access`,
  `documents.py:462`), including the existing `require_folder_in_subject` validation.
- `is_global` branch: allowed for the **document owner OR the space owner**, else **403**. Note
  `require_document_owner` (`access.py:236-246`) is document-owner-only — you need a slightly
  wider check here, because a space owner curating their own public space is a legitimate actor.
  Write it inline in the router or add a small helper next to `require_document_owner`; say which
  in your report.
- `is_global=True` while the parent space is **private** → **400**,
  `"Visibility only applies in public spaces."` Do **not** silently coerce here. (Upload keeps its
  silent coercion at `documents.py:357` — that path has a different contract and existing tests
  at `test_documents.py:313-331`. Leave it alone.)
- Response stays `DocumentResponse`.

Keep the route path and method identical so no other caller breaks.

## 2. Close the three visibility leaks

Each is a wrong guard letting a non-member of a public space reach an `is_global=False` document.

**(a) Study generation — yours.** `services/study/scope.py:46-79`.
`resolve_scope_document_ids` selects on `Document.subject_id == subject_id` (`scope.py:62`) with
no visibility check at all, so a non-member can generate a guide/quiz/deck whose content is drawn
from other people's hidden documents. Intersect the resolved ids with
`await visible_document_ids(session, subject, user_id)`, honouring the `None` = unrestricted
sentinel. There is already an intersection helper to copy the semantics from:
`_intersect_scopes` in `services/agents/rag_chat/agent.py:44-60`. You will need the caller
(`routers/study.py`, W0-A's file) to pass a `user_id` through — **check whether it already has one
in scope**; `study.py:112` runs `require_subject_access`, so a `user` object is present. If the
signature change is confined to `scope.py`'s own function and its callers already hold the value,
make it. If it forces an edit inside `routers/study.py`, **do not edit that file** — put the exact
one-line diff in your report for wave 2.

**(b) Page chat — hand off to W0-C.** `chat.py:180` uses `require_document_access`, which passes
for *any* document in a public space via the `subject_accessible` fallback (`access.py:87`). It
must use **`require_document_fetch_access`** (`access.py:201-233`), the guard that layers
`visible_document_ids` on top and 404s. That file is W0-C's. State this in your report as a
required one-line change; `03-chat-scope-backend.md` also instructs W0-C to make it, so it will
land — just do not race them for the file.

**(c) Status endpoint — yours.** `documents.py:476-501` (`GET /documents/{id}/status`) uses
`require_document_access` and leaks the filename and page count of a hidden document. Switch it to
`require_document_fetch_access`, matching what `documents.py:618` and `:655` already do.

## 3. Prove leave works, including the private-space path

No code change is expected in `subjects.py:840-878` — read it, confirm the logic, and only touch
it if you find a real defect. The reachable states are:

- caller is the **owner** → 400 (owners delete, they do not leave)
- caller is a **member** of a public space → 204, row deleted, `member_left` activity event
- caller is a **member of a private space** who joined by invite → **must also be 204.** The
  handler has no `is_global` check on the leave path (unlike `subscribe`, which 400s on private at
  `subjects.py:817-821`), so this should already work — but it has never been tested. If it turns
  out to be broken, fix it: a user invited into a private space must be able to get out.
- caller is **not a member** → 204 (idempotent, `subjects.py:869`)

Also verify `DELETE /subjects/{id}` (`subjects.py:700-736`): owner-or-admin, then
`session.delete(subject)` + best-effort `shutil.rmtree`. The ORM cascades cover `documents`,
`conversations`, `subject_members`; the DB `ON DELETE CASCADE` covers `folders`,
`activity_events`, `subject_invites`, `study_guides`, `quizzes`, `flashcard_decks`. **Nothing
orphans in the DB** — the only leak is on-disk files if `rmtree` raises, which is already logged.
Do not restructure this; just extend its test (§5).

One thing worth stating plainly in a docstring since W1-F will surface it to users: **leaving a
space leaves all of your data behind** — your uploaded documents, conversations, and study
artifacts stay in the space and remain visible to the owner. There is no cleanup path and this
plan does not add one. W1-F's confirm dialog must say so.

## 4. Docstrings carry the contract

Several docstrings in `access.py` (notably `visible_document_ids:90-126`) are the de-facto spec and
are read by future agents. Update them so they state the truth after your changes:
- that "hidden" means *hidden from non-members of a public space only*, never from members;
- that visibility is now editable post-upload and by whom;
- that `ensure_can_set_global` (`access.py:351-367`) remains a deliberate no-op.

Keep the house style — explain *why*, not *what*.

## 5. Tests

**Leave (`test_subjects_activity.py` or a new `test_subjects_membership.py`) — all new:**
- member of a **public** space leaves → 204, `subject_members` row gone, `member_left` event
  recorded, and the space disappears from that user's `GET /subjects/`
- member of a **private** space (joined via `POST /invites/{token}/accept`) leaves → 204
- owner attempts to leave → 400
- non-member leaves → 204, idempotent, no duplicate event
- leave then re-`subscribe` on a public space → 204/204, exactly one membership row

**Delete-space (`test_subjects.py:310-401`) — extend the existing cascade test** to also assert
that `subject_members`, `activity_events`, `subject_invites`, `study_guides`, `quizzes` and
`flashcard_decks` rows are gone. Today it only checks subjects/documents/chunks/conversations/
folders, which is why the membership cascade has never been verified.

**Visibility (`test_documents.py`):**
- `PATCH /documents/{id}` with only `is_global` flips it and leaves `folder_id` untouched
- `PATCH` with only `folder_id: null` moves to root and leaves `is_global` untouched ← the
  `model_fields_set` regression guard
- space owner may flip another member's document; an unrelated member may not (403)
- `is_global=True` in a private space → 400 with the exact message from C2
- after flipping a doc to `is_global=False`, a non-member browsing the public space no longer
  sees it in `GET /subjects/{id}/documents` and gets 404 from `/documents/{id}/status`

**Leaks (`test_access.py` + wherever study scope is tested):**
- `resolve_scope_document_ids` for a non-member of a public space excludes hidden documents
- a non-member's `GET /documents/{id}/status` on a hidden doc → 404

Run `python -m pytest -q` from `C:\Users\pipoj\PycharmProjects\papermind\backend`.

## Explicitly NOT your job

- Any frontend file. The UploadModal copy change is W1-F's, driven by contract C2's wording table.
- Changing `POST/DELETE /subjects/{id}/subscribe` to return a body (contract C3 — keep 204).
- Adding roles or a read/write split. There are exactly three privilege levels today (owner,
  member, public browser) and this plan does not add a fourth.
- `routers/chat.py` and `routers/study.py` — report the diffs, do not apply them.

## Report back

The exact `PATCH` semantics you shipped (especially the absent-vs-null handling), which of the
three leaks you closed yourself and which you handed off, whether private-space leave was already
working or needed a fix, and the pytest output.
