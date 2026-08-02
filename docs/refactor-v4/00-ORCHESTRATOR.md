# PaperMind Frontend Refactor v4 — Orchestrator

**Goal.** Turn the app from "a pile of pages" into a coherent product with one shell,
one navigation model, and three clear destinations:

| Destination | Purpose |
|---|---|
| `/` (authed) — **Home / My profile** | Who I am + every space I'm in, filterable, newest first |
| `/library` — **Discover** | Global catalogue of *public spaces I am not in yet*, searchable |
| `/space/:owner/:slug` — **Space workbench** | Materials on the left, viewer / **Learn** / activity on the right |

Everything else (chat, settings, public profile) hangs off those three.

---

## The seven changes the user asked for

1. Guest `/` stays the landing/login funnel. Authed `/` becomes the **profile home**:
   avatar + details + local-time greeting, then **my spaces as rows** (name, description,
   member avatars, public/private, owner/member), sorted by time, with filters.
2. A **Profile settings** button on that page → the existing account page (moved to `/settings`).
3. Clicking a space opens the **workbench**: materials in one pane, and **Learn lives here**,
   at space level — the standalone `/study` page goes away.
4. `/library` becomes **discovery only**: GitHub-repo-style rows, newest public space on top,
   server-side search, and **spaces I already own or joined are excluded**.
5. **One consistent shell.** The header must not change shape between pages (today chat gets a
   different one). Chat's look is the reference.
6. Chat's **PDF pane opens wide enough for a full A4 page** and supports **zoom**.
7. **Theme is light or dark only** — the "System" option is removed.

---

## Wave plan

Waves are barriers. Everything inside a wave runs in parallel and owns a **disjoint file set** —
no two agents in a wave write the same file. Later waves consume earlier waves' contracts, which
are frozen in these plan files so agents never have to guess.

```
WAVE 0  (foundation — 3 agents in parallel)
  A  01-backend-spaces-api.md      backend only: search/sort/members/joined_at + migration
  B  02-shell-nav-theme.md         layout, header, router, theme, design tokens
  C  03-shared-space-ui.md         types, api services, SpaceRow, filters, greeting

WAVE 1  (features — 4 agents in parallel, all depend on wave 0)
  D  04-profile-home.md            authed `/` + `/settings` move
  E  05-library-discovery.md       `/library` rewrite
  F  06-space-workbench.md         `/space/...` + Learn absorbed from `/study`
  G  07-chat-pdf.md                chat shell alignment + PDF sizing/zoom

WAVE 2  (integration — 1 agent, then orchestrator verifies)
  H  08-integration-tests-docs.md  typecheck, lint, vitest, pytest, README
```

**Why this order.** Wave 0-A defines the data the UI needs; 0-B defines the frame every page
renders into; 0-C defines the space row that both Home and Library render. Wave 1 cannot start
before all three land or its agents would each invent their own version of the same component.

---

## Frozen cross-cutting contracts

Wave-1 agents MUST use these exactly. They are specified here so parallel agents agree without
talking to each other.

### C1 — Route table (owned by 0-B)

| path | name | component | meta |
|---|---|---|---|
| `/login` `/register` `/forgot-password` `/reset-password` | — | unchanged | `{public:true}` |
| `/` | `home` | `pages/HomePage.vue` | `{open:true, title:'Home', shell:'page'}` |
| `/library` | `library` | `pages/LibraryPage.vue` | `{title:'Discover', shell:'page'}` |
| `/settings` | `settings` | `pages/ProfileSettingsPage.vue` | `{title:'Settings', shell:'page'}` |
| `/profile` | — | redirect → `/settings` | — |
| `/u/:username` | `user-profile` | `pages/UserProfilePage.vue` | `{title:'Profile', shell:'page'}` |
| `/space/:owner/:subjectSlug` | `space` | `pages/SpacePage.vue` | `{title:'Space', shell:'full'}` |
| `/chat` , `/chat/:owner/:subjectSlug` | `chat`, `chat-subject` | `pages/ChatPage.vue` | `{title:'Chat', shell:'full'}` |
| `/study/:owner/:subjectSlug` | — | redirect → `/space/:owner/:subjectSlug?tab=learn` | — |
| `/study` | — | redirect → `/` | — |
| `/join/:token` | `join` | unchanged | `{open:true, shell:'page'}` |
| `/choose-username` | `choose-username` | unchanged | `{shell:'bare'}` |
| `/:pathMatch(.*)*` | `not-found` | unchanged | `{shell:'page'}` |

`meta.shell`: `'page'` = header + `max-w-7xl` padded main · `'full'` = header + zero-padding
`h-[calc(100dvh-var(--app-header-h))]` main · `'bare'` = no header (auth pages).
Absent `meta.shell` on a `public:true` route ⇒ treated as `'bare'`.

### C2 — Header context (owned by 0-B)

`src/composables/useHeaderContext.ts`

```ts
export interface HeaderContext { label: string; to?: RouteLocationRaw; icon?: IconName }
export function useHeaderContext(): {
  crumbs: Ref<HeaderContext[]>
  setCrumbs(c: HeaderContext[]): void   // auto-cleared by the router on navigation
}
```
Pages that want a breadcrumb next to the brand (chat, space) call `setCrumbs([...])` in a
`watchEffect`. No page mounts its own `<AppHeader>` any more.

### C3 — `SubjectResponse` (owned by 0-A, mirrored in TS by 0-C)

```ts
interface Subject {
  id: number; name: string; slug: string; description: string | null
  created_at: string
  last_activity_at: string          // NEW — max(activity, doc upload, created_at)
  joined_at: string | null          // NEW — caller's subject_members.created_at; null if owner/not a member
  document_count: number; member_count: number
  is_global: boolean; is_owner: boolean; is_subscribed: boolean
  owner_username: string | null; owner: UserRef | null
  members: UserRef[]                // NEW — owner first, then up to 5 members (avatar stack)
  relation: 'owner' | 'member' | 'none'   // NEW — derived server-side
}
```

### C4 — Space list endpoints (owned by 0-A, wrapped by 0-C)

```
GET /subjects/?q=&sort=recent|joined|name|newest&visibility=all|public|private&relation=all|owner|member
    -> { subjects: Subject[] }        # spaces the caller owns OR is a member of

GET /subjects/public?q=&sort=newest|active|members|documents|name&limit=30&offset=0&exclude_mine=true
    -> { subjects: Subject[], total: number, has_more: boolean }
```
Defaults: `/subjects/` → `sort=recent`, all filters `all`. `/subjects/public` → `sort=newest`,
`limit=30`, `exclude_mine=true`.

### C5 — `SpaceRow.vue` (owned by 0-C)

One row component, used verbatim by both Home and Library.
```ts
defineProps<{ space: Subject; variant?: 'mine' | 'discover'; busy?: boolean }>()
defineEmits<{ open: [Subject]; join: [Subject]; leave: [Subject] }>()
// slot: #actions (trailing buttons)
```

### C6 — Theme (owned by 0-B)

`ThemePref = 'light' | 'dark'`. No `'system'`. Storage key `papermind_theme` unchanged.
No stored value ⇒ seed **once** from `prefers-color-scheme` (read one time, never re-read,
no live media listener). `useTheme()` still exports `{ theme, resolved, setTheme }` and
`resolved` is now just `theme` — keep the export so `GoogleSignInButton` needs no change.

### C7 — Naming

Backend/DB stays `subject`. Every user-visible string is **Space**. New frontend files use
`space*` naming; don't rename existing `subject*` API wrappers (churn without benefit).

---

## Ground rules for every agent

- **Absolute Windows paths** for every file operation: `C:\Users\pipoj\PycharmProjects\papermind\...`
- Match the surrounding code: Vue 3 `<script setup lang="ts">`, Tailwind v4 semantic tokens only
  (`bg-surface`, `text-ink-muted`, `border-line`, `text-accent`…) — **never** raw hex or
  `gray-*`/`slate-*` utilities. Both themes must look right.
- Reuse existing primitives: `AppIcon`, `AppModal`, `ConfirmModal`, `FormField`, `UserAvatar`,
  `UserChip`, `AlertBanner`, `SplitPane`, `.card`, `.btn-primary`, `.btn-ghost`, `.btn-outline`.
- Keep `vue-tsc` clean. Do not introduce `any`.
- Update or delete unit tests you invalidate — a red suite is not "done".
- Stay inside your file list. If you truly need a file another agent owns, note it in your
  final report instead of editing it.
- Do not `git commit`.

## Definition of done (orchestrator verifies)

```
cd frontend && npm run type-check && npm run lint && npm run test:unit
cd backend  && python -m pytest -q
```
plus a manual read-through of the three destinations for shell consistency.
