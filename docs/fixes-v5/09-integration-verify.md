# 09 — Integration, hand-offs, verification

**Wave 2 · Agent I.** Runs alone, after every wave-0 and wave-1 agent has reported.
Read `00-ORCHESTRATOR.md` first, then **read all eight agent reports** before touching anything.

Your job is not to build features. It is to make the sum of eight parallel diffs actually work,
apply the hand-offs those agents were forbidden from applying, and verify all ten reports against
real behaviour.

## 1. Apply the hand-offs

Wave agents were told to *report* diffs for files they did not own rather than edit them. Collect
them and apply them. Expected (confirm against the actual reports — do not apply from this list
blindly):

| from | file | change |
|---|---|---|
| W0-B | `backend/app/api/v1/routers/study.py` | pass `user_id` into `resolve_scope_document_ids` if the visibility fix needed it |
| W1-F | `backend/app/api/v1/routers/documents.py` | `await run_in_threadpool(...)` around the page render; `Cache-Control` + `ETag` on `GET /documents/{id}/pages/{n}/image` |
| W1-F | `frontend/package.json` | remove `pdfjs-dist` — it is **never imported in `frontend/src`** (verify with a grep before removing; a test comment at `SpacePage.spec.ts:62` mentions it, that is not an import) |
| W1-H | `frontend/src/pages/JoinPage.vue` | null `owner_username` falls back to `{ name: 'home' }`, not `/library` (which excludes joined spaces and is a dead end) |
| W1-H | `frontend/src/composables/useQuickSwitcher.ts` | "Your profile" → "View as public", for consistency with the new user-menu copy |
| W1-G | W1-F's viewer files | any new event W1-G needed and could not add |

If two reports request conflicting changes to the same file, **the orchestrator contract wins**;
if the contract is silent, prefer the smaller change and say so in your report.

## 2. Reconcile the seams

These are the places two agents' assumptions meet. Check each explicitly.

- **Alembic chain is linear.** `alembic history` must show
  `... -> b6f4a9c30e17 -> a3f1c7d9e204 -> b8d2e5a1c936`, with exactly one head. If W0-C wrote a
  wrong `down_revision`, fix it here — do **not** run `alembic merge`.
- **`documentsApi.move` vs `.update`.** W0-D kept `move` as a delegate; W1-F may have migrated call
  sites. Ensure exactly one code path reaches `PATCH /documents/{id}` and that the
  absent-vs-explicit-null `folder_id` semantics survive end to end (this is the regression that
  would silently unfile documents).
- **`ChatScope` round trip.** W0-C's `ConversationScope` (server) and W0-D's `ChatScope` (TS) must
  agree field for field, including the nullable `scope` on conversation payloads and W1-G's
  `WHOLE_SPACE_SCOPE` fallback.
- **`IconName` export.** W0-D exported the union; confirm no wave-1 agent duplicated a local copy.
- **Crumbs.** W1-F removed the Space crumb (#4); W1-H added no crumbs. `AppHeader`'s crumb nav
  should now render only for chat. Confirm it does not render an empty `<nav>`.
- **Leave vs Undo.** W1-F added Leave to the space page; W1-H removed the Discover Undo strip.
  Confirm no orphaned state, timers or test references remain from the strip.
- **Study visibility fix.** W0-B closed the `study/scope.py` leak, W0-A rewrote `study.py`'s
  queries. Confirm the two did not collide and that scope resolution still honours
  `visible_document_ids`.
- **Upload copy.** The strings W1-F shipped must match contract C2 exactly, and the words
  "Private" / "Only me" must not appear next to a document anywhere. Grep for them.

## 3. Run everything

```
cd C:\Users\pipoj\PycharmProjects\papermind\frontend
npm run type-check
npm run lint
npm run test:unit

cd C:\Users\pipoj\PycharmProjects\papermind\backend
python -m pytest -q
alembic upgrade head        # then confirm a single head
```
Fix what is broken. A failure caused by a contract violation gets fixed toward the contract, not
away from it. If a test was *correctly* invalidated by a deliberate behaviour change, update the
test and say which and why — do not delete a test to make a suite green.

## 4. Walk the ten reports

For each, state **verified / partially fixed / not fixed** with the evidence you used. Where a
test covers it, cite the test; where only manual reasoning covers it, say so plainly.

1. **Learn loads fast.** Guides paint before Decks finish; deck/quiz counts still correct
   (including `due_at IS NULL` counting as due); the composite indexes exist; hovering the Learn
   tab prefetches.
2. **Back from public profile.** `BackButton` on all three branches of `/u/:username`; cold load
   falls back into the app rather than out of it.
3. **One click opens a document.** Clicking the metadata line selects; the uploader chip no longer
   navigates away; folders stay expanded across space→space navigation; the viewer skeleton has
   non-zero size.
4. **No space name in the navbar.** `SpacePage` publishes no crumbs; the name still shows as the
   `<h1>` in `SpaceHeader`.
5. **Real gear icon.** `AppIcon name="settings"` is a toothed gear, legible at `h-4 w-4`, weight
   matched to its toolbar neighbours.
6. **Personal vs public profile.** The two doors are distinctly labelled; the self banner renders;
   both ways out work.
7. **Leave / delete a space.** Member sees Leave; owner sees Settings→Delete; leave works in a
   **private** space; the confirm text tells the truth about data staying behind.
8. **Join lands on the space.** From Discover **and** from an invite link; the null-owner case goes
   somewhere useful.
9. **Upload visibility is honest.** C2 wording; changeable after upload by the doc owner or space
   owner; the three leaks (study scope, page chat, status endpoint) are closed.
10. **Scoped chat.** All four scopes send the right request; opening a document no longer hijacks
    the composer; scope survives a reload; non-PDF page chat is blocked in UI and API.

## 5. Docs

- Update `README.md` (root) and `frontend/README.md` only where they now describe something false.
  Do not write a changelog nobody asked for.
- Add a short `docs/fixes-v5/10-RESULT.md`: what shipped, what was deliberately left, and the
  known gaps you found but did not fix. Follow the tone of `docs/refactor-v4/09-RESULT.md`.
- Record anything you discovered that the next round should pick up. Candidates already known:
  - Leaving a space orphans your documents, conversations and study artifacts in it. Intentional
    this round; there is no cleanup path and the confirm dialog now says so.
  - `access.py` has exactly three privilege levels (owner / member / public browser). Every member
    can upload, delete their own docs, chat and generate. No read-only role exists.
  - `POST /subjects/{id}/subscribe` returns 204 while `POST /invites/{token}/accept` returns a body
    — an asymmetry the frontend papers over.
  - `ensure_can_set_global` (`access.py:351-367`) is still a deliberate no-op.

## Constraints

- You may edit any file, but **prefer the smallest reconciling change**. You are not re-doing
  wave-1 work; if a feature is half-built, report it rather than rebuilding it.
- Do not `git commit`, `git push`, or create a branch.
- Do not start dev servers or Docker.

## Report back

The hand-offs applied, every seam you had to reconcile, the full output of all five verification
commands, the ten-report walkthrough with honest verdicts, and a ranked list of what is still
wrong. **If something is still failing, say so with the output** — a green summary over a red
suite is the one unacceptable outcome.
