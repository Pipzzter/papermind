# 08 — Integration, tests, docs

**Wave 2 · Agent H.** Runs after every wave-1 agent reports. Read all seven other plan files.

## Why

Seven agents wrote code against a frozen contract without seeing each other's diffs. This pass
makes the whole thing actually compile, run, and read as one product.

## Scope

You may touch **any** file — you're the only one running now.

## 1. Make it green

```
cd C:\Users\pipoj\PycharmProjects\papermind\frontend
npm run type-check
npm run lint
npm run test:unit

cd C:\Users\pipoj\PycharmProjects\papermind\backend
python -m pytest -q
```

Fix, don't suppress. No `// @ts-expect-error`, no `eslint-disable`, no `it.skip` to get to green.
If a test asserts behaviour we deliberately removed (the three-way theme toggle, chat's own
header, `DashboardView`, `StudyPage`, the client-side library grouping), delete or rewrite that
test — but say which in your report so nothing is quietly lost.

## 2. Dead code sweep

Grep and remove leftovers from the refactor:

- imports of deleted files (`DashboardView`, `StudyPage`, `librarySpaces`, `SpaceFilters`,
  `ProfilePage`)
- literal `to="/profile"` / `/study` links and `name: 'study'` route references — the router
  redirects cover URLs, but in-app links should point at the real destination
- `'system'` theme handling anywhere outside the migration path in `useTheme`
- the `compact` prop on `AppHeader` and every remaining passer of it
- `components/space/MemberAvatarStack.vue` if `components/spaces/MemberStack.vue` superseded it
- unused entries in `AppIcon.vue`? **No** — leave the icon set alone, it's cheap and shared.

## 3. Cross-cutting consistency pass

Read the three destinations side by side (`ProfileHomePage`, `LibraryPage`, `SpacePage`) plus
`ChatPage` and fix drift:

- **One header, one height, everywhere.** Verify no page mounts its own `<AppHeader>`.
- Heading scale, section spacing, and empty-state phrasing should match across pages.
- Every space row anywhere in the app is `SpaceRow` (except `UserProfilePage`'s public-space cards,
  which are intentionally card-shaped).
- Both themes: no raw `gray-*`/`slate-*`/hex utilities introduced by wave 1. Grep for
  `bg-white`, `text-black`, `#` in `class=` attributes under `src/`.
- `QuickSwitcher` (`composables/useQuickSwitcher.ts`) still lists Home / Discover / Chat pages —
  it has a hardcoded page list that will still say "Study". Update it.
- `NotFoundPage` links to `/library` — still valid, but check the label says "Discover".

## 4. Docs

- `C:\Users\pipoj\PycharmProjects\papermind\README.md` — update the sections describing pages,
  navigation, the study page, the theme options (now two), and the space API query params.
  Keep the existing tone and structure; this is an edit, not a rewrite.
- `C:\Users\pipoj\PycharmProjects\papermind\frontend\README.md` is stock Vue scaffolding — replace
  it with a short, real frontend README: stack, scripts, the route/shell model (`meta.shell`),
  the design-token rules, and where the shared space components live.
- Add `C:\Users\pipoj\PycharmProjects\papermind\docs\refactor-v4\09-RESULT.md`: what shipped per
  wave, the new route table, the new API params, what was deleted, and **known gaps / follow-ups**
  (be honest — anything an agent reported as not-done goes here).

## 5. Manual smoke (best effort)

Start the dev server (`npm run dev` in `frontend`) and confirm it boots without console errors,
and that `/`, `/library`, `/space/...`, `/chat`, `/settings` all render the same header. The
backend may not be running — a page that renders its error/empty state cleanly counts as a pass.
Do not spend more than a few minutes here; report what you could and couldn't verify.

## Report back

Command outputs (pass/fail counts), every test you deleted or rewrote and why, the dead code you
removed, and the honest known-gaps list.
