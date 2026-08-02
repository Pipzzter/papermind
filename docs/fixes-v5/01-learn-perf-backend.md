# 01 — Learn is slow: the backend half

**Wave 0 · Agent A.** Read `00-ORCHESTRATOR.md` first. Fixes report **#1** (backend side).
W1-E fixes the frontend half; you two never share a file.

## Why

> "on learn, when i click on guides or quizzes or flashcards they take forever to load."

Good news first, so you don't chase it: **no LLM runs on any GET.** Creation endpoints
(`study.py:137,224,449`) insert `status=PENDING`, commit, and hand off to
`asyncio.create_task` (`services/study/runner.py:58-62`) on a *separate* session
(`runner.py:51-55`). Providers wrap blocking SDK calls in `asyncio.to_thread`. The generation
path is clean.

The latency is **round trips**. Opening the Learn tab fires three parallel requests, and each one
does one DB query *per row* to compute a count:

| endpoint | lines | queries |
|---|---|---|
| `GET /study/decks` | `study.py:488-507`, `_deck_summary:769-790`, `_due_count:793-801` | `4 + 2·D` — **24 sequential round trips for 10 decks** |
| `GET /study/quizzes` | `study.py:265-281`, `_quiz_summary:747-754` | `4 + Q` |
| `GET /study/guides` | `study.py:182-191` | `4`, but see §3 |

Plus each of the three requests independently re-runs `get_current_user` (`api/deps.py:57`) and
`require_subject_access` (`access.py:145-155` → `get_subject_or_404` + `is_subject_member`) —
**9-12 identical queries to open one tab.**

## Files you own

```
C:\Users\pipoj\PycharmProjects\papermind\backend\app\api\v1\routers\study.py
C:\Users\pipoj\PycharmProjects\papermind\backend\app\db\session.py
C:\Users\pipoj\PycharmProjects\papermind\backend\alembic\versions\a3f1c7d9e204_add_study_list_indexes.py   (NEW)
C:\Users\pipoj\PycharmProjects\papermind\backend\tests\api\v1\routers\test_study*.py
C:\Users\pipoj\PycharmProjects\papermind\backend\tests\services\test_study_sampling.py
```
You may **read** `app/models/study.py` and `app/schemas/study.py` but do not change them, with the
single exception in §3 (a `deferred()` on one column) — call that out in your report.

## 1. Kill the N+1 in `list_decks` — the big one

`study.py:506` is `[await _deck_summary(session, d) for d in rows]`. Replace the per-deck helpers
with **one grouped aggregate** over all deck ids, executed once:

```python
now = datetime.now(timezone.utc)
counts = await session.execute(
    select(
        Flashcard.deck_id,
        func.count(Flashcard.id).label("card_count"),
        func.count(Flashcard.id)
            .filter((Flashcard.due_at.is_(None)) | (Flashcard.due_at <= now))
            .label("due_count"),
    )
    .where(Flashcard.deck_id.in_(deck_ids))
    .group_by(Flashcard.deck_id)
)
by_deck = {r.deck_id: (r.card_count, r.due_count) for r in counts}
```
Then build every `DeckSummary` from `by_deck.get(d.id, (0, 0))` — a deck with no cards must still
appear with zeroes, which is why you read from a dict with a default rather than joining.

Guard `deck_ids == []` (skip the query entirely; `IN ()` is a wart in some drivers).

`2·D + 1` queries become **1**. Do the same for `list_quizzes` (`study.py:280`) with
`group_by(QuizQuestion.quiz_id)`.

**Keep `_deck_summary` and `_quiz_summary`** — the single-object POST/GET paths still use them.
Do not delete them; just stop calling them from the list endpoints.

## 2. Add the composite indexes

Migration `a3f1c7d9e204_add_study_list_indexes.py`, `down_revision = "b6f4a9c30e17"` (contract C1).
Every existing index in `e5b9c3f1a8d2_add_study_tools.py` is single-column, so Postgres picks one,
filters the rest in memory, then sorts.

```
ix_study_guides_subject_user_created    ON study_guides    (subject_id, user_id, created_at DESC)
ix_quizzes_subject_user_created         ON quizzes         (subject_id, user_id, created_at DESC)
ix_flashcard_decks_subject_user_created ON flashcard_decks (subject_id, user_id, created_at DESC)
ix_flashcards_deck_due                  ON flashcards      (deck_id, due_at)
```
The last one is what makes §1's `due_count` an index range scan — the standalone `due_at` index
(`e5b9c3f1a8d2:378-393`) cannot help once `deck_id` is also in the predicate.

Write a real `downgrade()` that drops all four. Verify the exact filter/sort in each list endpoint
before you commit to the column order — if a list endpoint does not filter on `user_id`, drop it
from that index rather than carrying a column that prevents an index-only scan.

## 3. Stop hydrating `content_md` on the guides list

`study.py:182-191` does `select(StudyGuide)` — the whole entity, including `content_md`, a `Text`
column holding the entire generated markdown (`models/study.py:108`). `StudyGuideSummary`
(`schemas/study.py:80-93`) has no such field, so Pydantic discards every byte. The wire payload is
already correct; the waste is the DB→app transfer and the asyncpg decode.

Preferred fix (smallest blast radius): add `.options(defer(StudyGuide.content_md))` to the list
query only. Alternative: select explicit columns. **Do not** mark the column `deferred()` on the
model unless you check every other reader — `get_guide` (`study.py`) and the runner both need it,
and a model-level defer turns those into lazy loads that will explode on a closed session.

## 4. One access check instead of three — add `GET /study/overview`

```
GET /study/overview?subject_id=<int>
  -> StudyOverviewResponse { guides: StudyGuideSummary[], quizzes: QuizSummary[], decks: DeckSummary[] }
```
One `get_current_user`, one `require_subject_access`, then the three (now single-query) list
builders. This collapses ~12 auth/access queries into ~2 and removes the frontend's three-way
race entirely.

Implement it by extracting the body of each list endpoint into a private
`async def _guides_for(session, subject_id, user_id) -> list[StudyGuideSummary]` (and twins), then
have both the individual endpoints and `/overview` call them. **The three existing endpoints must
keep working with identical responses** — contract C6, and W1-E is required to degrade gracefully
if `/overview` 404s.

Add `StudyOverviewResponse` to `app/schemas/study.py`. That is the one schema addition you own;
it is additive so it cannot break W0-C or W1-E.

## 5. Batch the detail-view N+1 too

Same bug, second click:
- `study.py:522` `get_deck` → `_card_public:804-820` → `_document_filename:823-832`, **one SELECT
  per card**.
- `study.py:552` `review_next` — same, for a 20-card batch.
- `study.py:854` `_build_attempt_result` — one per question.

Fix all three the same way: collect the distinct non-null `source_document_id`s, run **one**
`select(Document.id, Document.filename).where(Document.id.in_(ids))`, and pass the
`{id: filename}` dict into `_card_public` / the result builder as a parameter. Give the parameter
a default of `None` meaning "look it up yourself" so the single-object callers are unaffected.

## 6. Tune the connection pool

`app/db/session.py:8` creates the engine with no pool arguments, so it runs on SQLAlchemy's
defaults (5 + 10 overflow). Background generation tasks share this pool with request handling.

```python
create_async_engine(
    settings.database_url,
    pool_size=20, max_overflow=10, pool_pre_ping=True, pool_recycle=1800,
)
```
Read the file first — match how `settings` is already referenced there, and do not change the
URL or the `echo` flag. Keep the test engine path (if there is a separate one) untouched.

## 7. Tests

In `backend/tests/api/v1/routers/test_study.py` (or a new `test_study_perf.py` if that file is
already large):

- **Correctness is the point, not speed.** Seed a subject with 3 decks — one with 0 cards, one
  with cards all due, one mixed (some `due_at` in the future, some `NULL`) — and assert
  `GET /study/decks` returns exactly the same `card_count`/`due_count` values the old
  per-deck helpers produced. `due_at IS NULL` must count as **due**; that is the existing
  semantic at `study.py:793-801` and it is easy to lose in a `.filter()` rewrite.
- Same shape for `list_quizzes` with a 0-question quiz in the mix.
- `GET /study/overview` returns the same three lists as the three individual endpoints for the
  same subject, and 403s for a user without subject access.
- `get_deck` / `review_next` still return the right `source_filename` per card after the batch
  rewrite, including a card whose `source_document_id` is `NULL` and one whose document row was
  deleted (`ON DELETE SET NULL`, `models/study.py:380`) — both must yield `None`, not a crash.
- If you want a guard against regressing the N+1, count queries with a SQLAlchemy
  `before_cursor_execute` event listener in the test and assert an upper bound. Only add this if
  the existing test suite already has a fixture that makes it cheap — do not build scaffolding.

Run `python -m pytest -q` from `C:\Users\pipoj\PycharmProjects\papermind\backend`.

## Explicitly NOT your job

- Any frontend file (W1-E owns `stores/study.ts`, `LearnTab.vue`, `SpaceTabs.vue`, `ScopePicker.vue`).
- The study-scope **visibility leak** at `services/study/scope.py:62` — that is W0-B's, and it is a
  security fix, not a perf fix. Do not touch that file.
- Caching layers, Redis, materialized views. Every fix here is a query rewrite or an index.

## Report back

Query counts before/after for each of the three lists (state your method), the exact index
definitions you shipped and any column you dropped from them after reading the query, whether
`/study/overview` landed, and the pytest output.
