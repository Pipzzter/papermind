# 03 — Shared: types, API wrappers, SpaceRow, filters, greeting

**Wave 0 · Agent C · frontend shared primitives only.**

## Why

Home and Library both render "a list of spaces, filtered and sorted". If two wave-1 agents each
build that, we get two divergent components and the shell inconsistency the user complained about
just moves down a level. This task builds the shared pieces first and freezes their API.

## Files you own

```
frontend\src\types\index.ts                                  (edit: Subject + new params)
frontend\src\api\services.ts                                 (edit: subjectsApi only)
frontend\src\components\spaces\SpaceRow.vue                  (new)
frontend\src\components\spaces\SpaceBadges.vue               (new)
frontend\src\components\spaces\SpaceFilterBar.vue            (new)
frontend\src\components\spaces\MemberStack.vue               (new)
frontend\src\components\spaces\spaceFilters.ts               (new)
frontend\src\components\spaces\__tests__\*.spec.ts           (new)
frontend\src\composables\useGreeting.ts                      (new)
frontend\src\composables\__tests__\useGreeting.spec.ts       (new)
```
(all under `C:\Users\pipoj\PycharmProjects\papermind\`)

Do **not** touch any page, the router, `main.css`, or `api/client.ts`.

## 1. Types

Extend `Subject` in `types/index.ts` to ORCHESTRATOR C3 exactly:
`last_activity_at: string`, `joined_at: string | null`, `members: UserRef[]`,
`relation: 'owner' | 'member' | 'none'`. Keep every existing field.

Add:

```ts
export type MySpaceSort = 'recent' | 'joined' | 'name' | 'newest'
export type DiscoverSort = 'newest' | 'active' | 'members' | 'documents' | 'name'
export interface MySpacesQuery { q?: string; sort?: MySpaceSort; visibility?: 'all'|'public'|'private'; relation?: 'all'|'owner'|'member' }
export interface DiscoverQuery { q?: string; sort?: DiscoverSort; limit?: number; offset?: number; exclude_mine?: boolean }
export interface PublicSubjectListResponse { subjects: Subject[]; total: number; has_more: boolean }
```

## 2. API wrappers

In `services.ts`, `subjectsApi`:

```ts
list(params?: MySpacesQuery): Promise<SubjectListResponse>          // GET /subjects/
listPublic(params?: DiscoverQuery): Promise<PublicSubjectListResponse> // GET /subjects/public
```
Build the query string by skipping `undefined`/empty values so a bare `list()` sends no params
and behaves exactly as today. Everything else in `subjectsApi` is untouched.

Backend contract is `01-backend-spaces-api.md` §3–§4.

## 3. `MemberStack.vue`

Overlapping avatar stack from `UserRef[]`.
```ts
defineProps<{ members: UserRef[]; total?: number; size?: 'xs'|'sm'; max?: number }>()  // max default 4
```
Reuse `components/ui/UserAvatar.vue`. Overlap with `-space-x-2` and a ring in the surface colour
so they read as separate discs in both themes. If `total > shown`, render a final `+N` disc.
`title` on each avatar = full name or `@username`. Whole stack is `aria-label`ed
`"{total} members"` and the individual avatars are `aria-hidden`.

There is already a `components/space/MemberAvatarStack.vue` used by the space page — read it,
and if it is a clean superset, re-export it instead of duplicating. Otherwise build this one and
leave the old alone (agent F may retire it).

## 4. `SpaceBadges.vue`

Renders the pill row for a space using the `.badge` classes from `main.css` (agent B adds them):
- `Public` (accent) or `Private` (muted)
- `Owner` when `relation === 'owner'`, `Member` when `'member'`
- optional `Joined {relative}` when `joined_at` is set and prop `showJoined` is true

## 5. `SpaceRow.vue` — the frozen C5 component

```ts
defineProps<{ space: Subject; variant?: 'mine' | 'discover'; busy?: boolean }>()
defineEmits<{ open: [Subject]; join: [Subject]; leave: [Subject] }>()
```

A **row**, not a card — full width, `.row-card`, `px-4 py-3.5`, laid out as:

```
[ avatar/monogram ] name · @owner        [badges]              [members stack]  [actions]
                    description (1 line, truncated)
                    N materials · M members · updated {relative}
```

- The name is a `RouterLink` to `{name:'space', params:{owner: space.owner_username, subjectSlug: space.slug}}`
  when `owner_username` exists; otherwise render plain text (no dead links).
- `variant="discover"` shows `@owner` prominently (GitHub-repo feel) and a **Join** button
  (`join` emit) unless `relation !== 'none'`.
- `variant="mine"` (default) shows the `#actions` slot; the parent supplies Open / Chat / Learn.
- The whole row is keyboard reachable: the row is not a button, but the name link is the primary
  target and the row gets `focus-within` styling.
- Relative time: write a tiny `formatRelative(iso: string)` helper — reuse
  `components/space/time.ts` if it already exports one; import it rather than duplicating.

Snapshot-free unit test: renders name/description/counts, hides Join for `relation:'owner'`,
emits `join` on click.

## 6. `SpaceFilterBar.vue` + `spaceFilters.ts`

`spaceFilters.ts` holds the **pure** parts so they are testable without mounting:

```ts
export const MY_SPACE_SORTS: { value: MySpaceSort; label: string }[]
export const DISCOVER_SORTS: { value: DiscoverSort; label: string }[]
export interface SpaceFilterState { q: string; sort: string; visibility: 'all'|'public'|'private'; relation: 'all'|'owner'|'member' }
export function defaultFilters(mode: 'mine'|'discover'): SpaceFilterState
export function hasActiveFilters(s: SpaceFilterState, mode: 'mine'|'discover'): boolean
export function toQuery(s: SpaceFilterState, mode: 'mine'|'discover'): MySpacesQuery | DiscoverQuery
```

`SpaceFilterBar.vue`:
```ts
defineProps<{ modelValue: SpaceFilterState; mode: 'mine'|'discover'; count?: number; loading?: boolean }>()
defineEmits<{ 'update:modelValue': [SpaceFilterState] }>()
```
- a search input (`AppIcon name="search"`, clear button when non-empty) that **debounces 250ms**
  before emitting — the parent hits the network on every emit
- segmented controls for visibility and relation (`mine` mode only), a `<select>` for sort
- a "Clear" ghost button when `hasActiveFilters`
- wraps gracefully on mobile; do not use a fixed grid

Test `spaceFilters.ts` directly (defaults, `hasActiveFilters`, `toQuery` omits `all`/empty).

## 7. `useGreeting.ts`

```ts
export function greetingFor(hour: number): string   // pure, exported for tests
export function useGreeting(): { greeting: ComputedRef<string>; todayLabel: ComputedRef<string> }
```
Uses the **browser's local time** (`new Date().getHours()`), which is what the user asked for.
Buckets: `<5` Good night · `<12` Good morning · `<18` Good afternoon · `<22` Good evening ·
else Good night. `todayLabel` = `toLocaleDateString(undefined, { weekday:'long', month:'long', day:'numeric' })`.
Recompute on a 60s interval started on mount and cleared on unmount, so an open tab doesn't say
"Good morning" at 9pm. Test `greetingFor` across boundaries.

## Report back

The exact prop/emit signatures of `SpaceRow`, `SpaceFilterBar`, `MemberStack` and the
`spaceFilters.ts` exports — wave-1 agents consume these verbatim.
