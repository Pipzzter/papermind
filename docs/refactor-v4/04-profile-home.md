# 04 — Authed `/` becomes the profile home

**Wave 1 · Agent D.** Depends on wave 0 (A: API, B: shell/router, C: SpaceRow/filters/greeting).
Read `00-ORCHESTRATOR.md` and `03-shared-space-ui.md` first — the components you need already exist.

## Why

> "When user logs in, the home page should be actually profile page. There you should have your
> current spaces that you are in, sorted by time, and with filter... it should first say my profile
> picture, details about me, the good morning message... all my spaces one under another, in lines...
> name, description, and small icons of who else is inside the space... if the space is public,
> private, if I own it. I should have a profile settings button that takes me to the profile
> settings page, that page is okay."

Today authed `/` renders `DashboardView.vue` — quick-action cards, 5 recent conversations, 6 space
*cards*. It's a dashboard, not a profile. Replace it.

## Files you own

```
frontend\src\pages\HomePage.vue                       (edit)
frontend\src\pages\ProfileHomePage.vue                (new)
frontend\src\pages\DashboardView.vue                  (DELETE)
frontend\src\pages\__tests__\DashboardView.spec.ts    (DELETE)
frontend\src\pages\__tests__\ProfileHomePage.spec.ts  (new)
frontend\src\pages\ProfilePage.vue        -> rename to ProfileSettingsPage.vue
frontend\src\pages\__tests__\ProfilePage.spec.ts -> rename to ProfileSettingsPage.spec.ts
frontend\src\components\profile\ProfileIdentityCard.vue   (new)
frontend\src\components\profile\__tests__\*.spec.ts
```
(all under `C:\Users\pipoj\PycharmProjects\papermind\`)

The router already points `/settings` at `ProfileSettingsPage.vue` (agent B) — your rename is
what makes type-check green again.

## 1. `HomePage.vue`

Stays the two-line switch, but authed now renders `ProfileHomePage`:

```vue
<LandingView v-if="!auth.isAuthenticated" />
<ProfileHomePage v-else />
```
Keep `pages/__tests__/HomePage.spec.ts` passing (update the mocked component name).

## 2. `ProfileHomePage.vue` — layout

Two stacked sections inside the standard `max-w-7xl` page shell (the layout provides the padding —
do not add your own outer max-width).

### 2a. Identity block — `ProfileIdentityCard.vue`

```
[  large avatar 80px  ]   Good morning, Pipo                    [ Profile settings ]
                          Friday, July 31                       [ View public profile ]
                          Pipo Jordanoski · @pipoj              [ New space ]
                          bio line, truncated to 2 lines
                          github.com/pipoj · joined March 2025
```

- avatar: `UserAvatar` at `lg`; falls back to initials (most users have no `avatar_url` — only
  Google sign-ins do; do not build an upload, there is no endpoint)
- greeting: `useGreeting()` from wave 0 — browser-local, updates itself
- "Profile settings" → `{ name: 'settings' }`, primary-outline
- "View public profile" → `{ name:'user-profile', params:{ username } }`, hidden when the user has
  no username
- "New space" → opens the existing `components/home/NewSubjectModal.vue`; on success, refresh the
  list and toast
- If `auth.user` is null but authenticated (session unreachable), render a skeleton, not a crash.

### 2b. My spaces

```
My spaces  (12)
[ SpaceFilterBar mode="mine" ]
[ SpaceRow ] [ SpaceRow ] [ SpaceRow ] ...
```

- Data: `subjectsApi.list(toQuery(filters,'mine'))`. **Server-side** filtering and sorting — send
  `q`/`sort`/`visibility`/`relation` and re-fetch on change (the bar already debounces search).
- Default sort `recent` ("sorted by time" = most recently active first). The sort `<select>` offers
  Recently active · Recently joined · Newest · Name.
- Each row uses `SpaceRow variant="mine"` with an `#actions` slot: **Open** (space page),
  **Chat** (`/chat/{owner}/{slug}`), **Learn** (`/space/{owner}/{slug}?tab=learn`). Collapse the
  secondary two into an overflow "⋯" menu below `sm`.
- Member avatars come from `space.members` (wave 0 added them) — no per-row fetch. Never N+1 here.
- Loading: 4 skeleton rows using the existing `.skeleton` utility, not a spinner.
- Empty states, distinct:
  - no spaces at all → onboarding card: "Create your first space" + "Browse the library"
  - spaces exist but filters match none → "No spaces match" + Clear filters
- Errors → `AlertBanner` with a Retry.

### 2c. Recent conversations — keep, demoted

`DashboardView` had a genuinely useful "recent conversations" list. Keep it as a compact
**third section** below the spaces (top 5 from `chat.loadAllConversations()`), each linking to
`/chat/{owner}/{slug}?c={id}`. Hide the whole section when empty. Don't rebuild it — lift the
markup out of `DashboardView.vue` before you delete that file.

## 3. `ProfileSettingsPage.vue`

Rename only. The user said this page "is okay" — do **not** redesign it. Two small changes:

- update the page's heading/back-link wording so it reads as *Settings* reached from Home
- its "My spaces & sharing" section stays (it's the invite/member manager, not a duplicate of the
  home list) — but retitle it "Sharing & members" so it doesn't read as a second space list

Fix any import of `ProfilePage.vue` elsewhere in the app (grep for it — `UserMenu`, `NotFoundPage`,
`ChatPage` may link `/profile`; the route redirect covers URLs, but update literal `to="/profile"`
links to `{ name: 'settings' }`). If a file you'd need to edit is owned by another agent
(`UserMenu.vue` is agent B's), note it in your report instead.

## 4. Tests

`pages/__tests__/ProfileHomePage.spec.ts`: mount with a stubbed `subjectsApi.list`, assert the
greeting renders, that N rows render, that changing the sort re-queries with the new `sort` param,
and that the empty state appears for `[]`.

## Report back

Screens/sections built, what you deleted, any cross-owned file you had to leave alone.
