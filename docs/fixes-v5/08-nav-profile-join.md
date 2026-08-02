# 08 — Getting back: profile navigation and the join redirect

**Wave 1 · Agent H.** Read `00-ORCHESTRATOR.md` first. Fixes **#2**, **#6**, **#8**.
Uses W0-D's `BackButton.vue` (contract C5).

## Why

> #2 "When i click view public profile on homepage, i cannot get back to not public view."
> #6 "when i click on my my personal profile, i am taken on the public view. should it be like
>     that? or should i be taken to my personal account. nevertheless, i need to somehow get back
>     from there. maybe back icon or something, no matter which icon i click"
> #8 "when i click join on a space, i should be taken to the space page itself."

**#2 and #6 are the same defect seen from two doors.** `/u/:username` has **no back affordance of
any kind** — no back button, no breadcrumb (`UserProfilePage.vue` never imports
`useHeaderContext`, and `router.afterEach` cleared the crumbs at `router/index.ts:215`), and the
app contains **zero `router.back()` calls**. The only escape is noticing the header's "Home" nav
link. Both doors into it are correctly aimed but badly labelled:

- `ProfileIdentityCard.vue:120-128` — "View public profile" → `{name:'user-profile'}` (report #2)
- `UserMenu.vue:126-135` — "Your public profile" → `/u/${username}` (report #6)

`isSelf` already exists at `UserProfilePage.vue:35-40` and is used only to show an "Edit profile"
link (`:185-192`) and to reword an empty state (`:248-252`). It is not used for navigation at all.

**#8 is an inconsistency between two join paths.** `JoinPage.vue:113` already does
`router.replace(spaceTarget(res))` → `/space/:owner/:slug` (the accept response carries
`owner_username` + `slug`, `types/index.ts:570-576`). But `LibraryPage.vue:196-218` **removes the
row, starts a 10s Undo timer, and navigates nowhere** — leaving the user on Discover looking at a
gap where the space used to be, with a toast pointing at "your home page".

## Files you own

```
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\pages\UserProfilePage.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\pages\ProfileHomePage.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\pages\ProfileSettingsPage.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\pages\LibraryPage.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\profile\ProfileIdentityCard.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\layout\AppHeader.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\components\layout\UserMenu.vue
C:\Users\pipoj\PycharmProjects\papermind\frontend\src\router\index.ts
+ the __tests__ for each of the above
```
`components/ui/BackButton.vue` is W0-D's — **use it, do not modify it**. `components/spaces/SpaceRow.vue`
is nobody's this round; if #8 needs a change there, report the diff instead of editing it.

---

## 1. Answer the question in report #6, in the product

> "should it be like that? or should i be taken to my personal account."

**Both destinations are legitimate — the failure is that they are indistinguishable and one-way.**
`/` is your personal home (avatar, details, your spaces, recent conversations) and `/u/:you` is the
public page strangers see. Keep both. Make the difference obvious and make the door swing both ways.

### (a) Every `/u/:username` page gets a back affordance

Put `<BackButton />` at the top-left of `UserProfilePage.vue`, above the identity card, on **every**
branch of the template — the loaded profile (`:151`), the **not-found card** (`:111-134`, whose only
current escape is a link to `/library`), and the **error card** (`:137-148`). Being stranded on an
error state is worse than being stranded on a profile.

Use the history-aware form (no `to` prop) so it returns wherever the user came from — Home,
Discover, a space's owner chip, the quick switcher — with `fallback` `{ name: 'home' }` for a cold
load or an external referrer. That is exactly why C5 specified the history guard.

This single change closes report #2 and the second half of report #6.

### (b) Viewing your own public profile says so

When `isSelf` is true (`UserProfilePage.vue:35-40`), render a quiet banner above the card:

> **This is your public profile** — this is how other people see you.
> [Back to my home] [Edit profile]

"Back to my home" → `{ name: 'home' }`; "Edit profile" → `{ name: 'settings' }` (the existing link
at `:185-192` — fold it into the banner rather than having two). Use `AlertBanner` if its tone
suits; otherwise a `.card` with muted text. Do not make it loud — it is orientation, not an alert.

### (c) Label the two doors so they stop being confusable

`UserMenu.vue:97-154` currently reads: Home · Your public profile · Profile settings · Log out.
The user clicked something and got "the public view", so the labels are not carrying their weight.
Retitle and group:

| item | label | destination |
|---|---|---|
| 1 | **My home** | `/` |
| 2 | **Profile settings** | `{ name: 'settings' }` |
| — | *(divider)* | |
| 3 | **View as public** ‹with the `globe` icon› | `/u/${username}` |
| 4 | **Log out** | — |

Putting "View as public" below a divider and giving it the `globe` icon makes it read as "preview
how others see me" rather than "my profile". Apply the same treatment to
`ProfileIdentityCard.vue:120-128` ("View public profile" → **"View as public"**) and to
`ProfileSettingsPage.vue:302-309` so all three doors use one phrase.

Also fix a smaller trap while you are in `UserMenu.vue`: the avatar trigger (`:77-87`) only opens
the dropdown and never navigates, which is correct — leave it, but confirm it has a clear
`aria-label`.

`useQuickSwitcher.ts:70-79` has a "Your profile" → `/u/${username}` entry. It is **not in your file
list**; report the one-line label change rather than editing it.

### (d) Do not add crumbs here

It is tempting to publish a breadcrumb for `/u/:username`. Don't — W1-F is *removing* the Space
page's crumb for report #4, and adding one here would push the app in two directions at once. The
`BackButton` is the answer; the header stays as it is apart from §1(c).

---

## 2. Report #8 — joining takes you to the space

`LibraryPage.vue:196-218` succeeds, removes the row (`removeRow`, `:179-186`), stores `lastJoin`
for a 10s Undo strip (`:203-204`, rendered `:325-353`), toasts, and stops.

**Change it to navigate**, matching what `JoinPage.vue:113` already does:

```ts
await subjectsApi.subscribe(space.id)
toast.success(`Joined “${space.name}”`)
router.push({ name: 'space', params: { owner: space.owner_username, subjectSlug: space.slug } })
```
The row already carries `owner_username` and `slug` (`SpaceRow.vue:51-59`), and `POST /subscribe`
stays a 204 with no body (contract C3) precisely because the frontend does not need one.

**The Undo strip must go.** It cannot survive a navigation, and it is now redundant: W1-F is adding
a **Leave space** button to the space page you just landed on — which is a better undo, because it
is where the user is and it is not on a 10-second fuse. Delete `lastJoin`, `undoJoin`, `undoTimer`,
`dismissUndo`, the strip markup at `:325-353`, and any state that only served them. Keep `leave()`
(`:245-269`) — a row can still report `relation: 'member'` after `exclude_mine` is off.

**Guard the null owner.** `owner_username` is nullable (an owner who never picked a handle, or a
deleted account). `JoinPage.vue:100-104` degrades to `/library` — which is a **dead end**, because
Discover excludes spaces you have joined (`exclude_mine: true`, `LibraryPage.vue:95`), so the user
lands on a page that deliberately hides what they just joined. Do better in both places: when
`owner_username` is null, go to `{ name: 'home' }`, where the space now appears in "my spaces".

`JoinPage.vue` is not in your file list — put that one-line fallback change in your report.

Also switch `LibraryPage`'s push to the **named route** with params rather than a template string,
so params are encoded properly (the route is `router/index.ts:103-106`).

---

## 3. `router/index.ts`

You own it, but expect to change almost nothing. Verify only:
- `router.afterEach` still clears crumbs (`:212-216`) — W1-F depends on this for report #4.
- The `/u/:username` route (`:94-99`) keeps `shell: 'page'`; the `BackButton` lives in the page,
  not the shell.
- No new route is needed for any of this.

If you find yourself adding routes, stop and re-read — this task is about affordances, not URLs.

---

## 4. Tests

- `UserProfilePage.spec.ts`: a `BackButton` renders on the loaded, not-found **and** error
  branches; when `isSelf`, the "this is your public profile" banner renders with working
  "Back to my home" and "Edit profile" links; when not self, the banner is absent.
- `BackButton` integration: from `/` → `/u/:me`, pressing back returns to `/`; on a cold load of
  `/u/:someone` it replaces to `{ name: 'home' }` instead of leaving the app.
- `UserMenu.spec.ts`: the four items in the new order with the new labels and destinations.
- `ProfileIdentityCard.spec.ts` — **this spec asserts the current targets at `:42-47`**; update it
  for the new label (the destination is unchanged).
- `ProfileSettingsPage.spec.ts` — asserts `/u/` copy at `:84,:89`; update for the new label.
- `LibraryPage`: joining calls `subscribe` then pushes the named `space` route with the row's
  `owner_username` + `slug`; a null `owner_username` pushes `{ name: 'home' }`; the Undo strip is
  gone and no test references it.

## Explicitly NOT your job

- `BackButton.vue` itself (W0-D), `SpaceRow.vue`, `JoinPage.vue`, `useQuickSwitcher.ts` — report
  diffs for the last three.
- Adding breadcrumbs anywhere.
- Any backend file.
- Redesigning the profile pages. Three of the four changes here are copy, ordering and one small
  component placement.

## Verify

```
cd C:\Users\pipoj\PycharmProjects\papermind\frontend
npm run type-check && npm run lint && npm run test:unit
```

## Report back

The final user-menu ordering and labels, where `BackButton` landed on each `/u/:username` branch
and how the history fallback behaves, confirmation the Undo strip is fully removed with no dead
state, and the three hand-off diffs (`JoinPage.vue` null-owner fallback, `useQuickSwitcher.ts`
label, `SpaceRow.vue` if you needed it).
