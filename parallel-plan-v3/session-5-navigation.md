# Session 5 — Universal navigation, home dashboard & chat shell

You are working on **PaperMind** at `C:\Users\pipoj\PycharmProjects\papermind`. Work
**autonomously to completion**; absolute Windows paths. Read `parallel-plan-v3/PRODUCT.md`
(§4.6 dashboard, §4.9 chat nav, §4.15 global nav, §5 demo path),
`parallel-plan-v3/DECISIONS.md` (D6, D7, D8, D9), `parallel-plan-v3/CONTRACTS.md` (C6, C7), and
`parallel-plan-v3/DESIGN.md` (§8 shell/switcher, §7 chips, §10 contrast).

> **Precondition:** WAVE 1 is merged to `main`; you run in Wave 2 alongside Session 4. You depend
> on: Session 0's `AppHeader` v2 (`compact` prop + `#context` slot) + `ThemeToggle` + `UserChip`;
> Session 2's `chatApi.listAllConversations` (already exists pre-v3) + `subjectsApi` owner data +
> `uploaded_by`. You must NOT depend on Session 4's `SpacePage` at build time (parallel) — link
> to `/space/:owner/:slug` by URL string (the route lands when S4 merges; until then those links
> 404 gracefully, which Session 6 verifies post-merge). If `AppHeader` lacks the `compact` prop/
> `#context` slot, STOP and report. **No migrations; no new endpoints.**

## Setup
```powershell
git -C C:\Users\pipoj\PycharmProjects\papermind worktree add C:\Users\pipoj\PycharmProjects\papermind-wt-nav -b feat/navigation main
```
Work exclusively in the `-wt-nav` worktree.

## Verified facts (trust)

- `frontend\src\layouts\DefaultLayout.vue`: `isBare = isChatPage || isAuthPage`, where
  `isChatPage = route.path.startsWith('/chat')`. Today chat is bare (no shell). To put the global
  header on chat, **stop treating `/chat` as bare** and let `ChatPage.vue` render `AppHeader`
  in `compact` mode itself (cleanest, since chat is full-height and manages its own scroll). Pick
  ONE approach and keep it consistent: recommended = keep `isChatPage` bare in `DefaultLayout`
  but have `ChatPage.vue` mount `<AppHeader compact>` as its own top row (replacing the bespoke
  bar). Document the choice.
- `frontend\src\pages\ChatPage.vue`: `flex h-screen flex-col`; a **bespoke top bar** (BrandMark
  → `/`, a divider, the space-context breadcrumb "Space" / "Space › Folder" / "No Space
  selected", and `<UserMenu>` on the right) followed by the body `flex flex-1`:
  `<ConversationSidebar>` | resizable `<ChatPanel>` | `<MaterialsPanel>` (with `<DocumentViewer>`
  overlaid). Retire the bespoke bar; move the breadcrumb into `AppHeader`'s `#context` slot; the
  header now also carries Home/Library/Chat/Study links + ThemeToggle + UserMenu, fixing the
  dead-end. Keep the 3-pane body and all streaming behavior untouched.
- `frontend\src\components\chat\MaterialsPanel.vue`: right panel — breadcrumb + space switcher +
  "Add material" CTA (opens `UploadModal`) + `SubjectTree`. Its document rows should now show the
  uploader micro-chip (`uploaded_by` `UserChip size="xs"`), matching the Space page.
- `frontend\src\pages\HomePage.vue` after Session 3 is a switcher: guest → `LandingView`, authed
  → `DashboardPlaceholder` (interim). You replace the authed branch with the real
  `DashboardView`. Session 3's report says exactly which line to swap.
- Data available for the dashboard: `chatApi.listAllConversations()` →
  `ConversationSummary[] {id, subject_id, subject_name, title, created_at, updated_at}`;
  `materials.subjects` (`Subject[]` with counts + `owner_username`/`owner`). No new endpoints.
- `AppModal.vue` (focus trap/Esc/backdrop) is the base for the quick switcher. `useTheme`,
  `useToast`, `AppIcon` available.

## File ownership
**Frontend only.** `frontend\src\pages\ChatPage.vue` (retire bespoke bar → compact AppHeader),
`frontend\src\components\chat\MaterialsPanel.vue` (uploader chips + breadcrumb→Space-page link),
`frontend\src\layouts\DefaultLayout.vue` (only if your chosen approach needs it — minimize),
new `frontend\src\pages\DashboardView.vue` (+ small `components\home\` dashboard widgets),
`HomePage.vue` (swap the authed branch to `DashboardView`), new
`frontend\src\components\ui\QuickSwitcher.vue` + `frontend\src\composables\useQuickSwitcher.ts`
(global Ctrl/Cmd+K), and the mount point for the switcher (in `App.vue` or `DefaultLayout.vue` —
whichever renders on all authed pages; `App.vue` is safest). New Vitest specs.

> **Merge-safety:** `router\index.ts` is edited by Session 4 (adds `/space`). You generally don't
> need to touch the router (the home route already exists with `meta.open`). If you must, edit
> ONLY the `home` route's `component`/comment in a clearly-marked block; leave everything else.
> Do NOT edit `LibrarySubjectCard.vue` (Session 4) — the Library→Space retarget is theirs.

## Tasks

### 1. Global header on chat (PRODUCT §4.9, §4.15 — the dead-end fix)
Replace ChatPage's bespoke top bar with `<AppHeader compact>` carrying the space-context
breadcrumb in the `#context` slot. The breadcrumb text (Space / Space › Folder / No Space
selected) is unchanged in content, but the Space name now **links to `/space/{owner}/{slug}`**.
Nav links (Home/Library/Chat/Study), ThemeToggle, and UserMenu are all present via AppHeader, so
identity/logout/settings and cross-app nav are reachable without leaving chat. Preserve the
full-height 3-pane layout below the header (adjust the flex/height math so the header + body fill
the viewport with no double scrollbars). Do not touch SSE/`_runStream`/ConversationSidebar logic.

### 2. Materials attribution in chat (D5)
`MaterialsPanel.vue` (and the tree rows it renders): show `uploaded_by` as a `UserChip
size="xs"` on each document row, consistent with the Space page. Breadcrumb/space name →
`/space/{owner}/{slug}` link.

### 3. Home dashboard (PRODUCT §4.6)
`DashboardView.vue` (authed `/`): greeting (time-of-day + `full_name`/username) + date; quick
actions (New space → NewSubjectModal or Library; Upload material → Library/space picker; Start
chatting → `/chat`); **Recent conversations** (top 5 from `listAllConversations`, title + space +
relative time → open in chat); **Your spaces** (up to 6 `Subject` cards → Space page, with
member/doc counts + owner chip, reuse `LibrarySubjectCard`) + "All spaces →" (`/library`). New-
user empty state: onboarding card ("Create your first space", "Have an invite link?" hint,
pillar iconography). Swap `HomePage.vue`'s authed branch to render this; delete/retire
`DashboardPlaceholder`. `.skeleton` while loading; toast on load error (don't silently swallow).

### 4. Quick switcher (PRODUCT §4.15, DESIGN §8)
`useQuickSwitcher.ts` + `QuickSwitcher.vue` (on `AppModal`), mounted once on all authed pages
(`App.vue`). `Ctrl/Cmd+K` opens it (global keydown listener; ignore when typing in an input
unless the combo is pressed; Esc/backdrop closes). Input on top; grouped, fuzzy-filtered results
over: **Pages** (Home, Library, Chat, Study, Account, Your profile), **Spaces**
(`materials.subjects` → Space page), **Recent conversations** (`listAllConversations` → chat).
↑/↓ moves selection, Enter navigates, click navigates. Client-side only (no endpoint).
`aria-label="Quick switcher"`, `role="dialog"`, results `role="listbox"`/`option`. Reduced-
motion friendly.

### 5. Final terminology & a11y sweep (in owned files)
Ensure "Space" (never "Subject") in all copy you touch; every new interactive control keyboard-
reachable with a visible focus ring; the switcher and header nav have proper aria; both themes
correct (DESIGN §13) on chat, dashboard, and the switcher.

## Verification
`npm run build` + `npm run test:unit` green; Vitest: dashboard renders recent convs + spaces
from mocked stores and the empty state for a new user; QuickSwitcher opens on Ctrl+K, filters,
Enter navigates (mock router); chat header renders nav + breadcrumb link. Manual (PRODUCT §5):
in chat you can now click Library/Study/Home and the UserMenu without the logo-only escape; the
breadcrumb opens the Space page; Ctrl+K jumps to a space and a recent chat; authed `/` shows the
dashboard; toggle theme on chat + dashboard + switcher. No double scrollbars in chat.

## Definition of done
Chat uses the compact global header (dead-end fixed) with a Space-linking breadcrumb; materials
rows show uploader chips; authed Home dashboard with recent chats + spaces; global Ctrl+K quick
switcher; dual-theme + a11y correct; builds/tests green. Commit to `feat/navigation`; no merge;
no push.

## Final report
The chat-shell approach chosen (and any `DefaultLayout` change); the exact `HomePage` branch swap
(vs Session 3's note); the switcher's data sources + key handling; any place you linked to
`/space/...` that needs Session 4's route (Session 6 verifies post-merge); a11y notes; deferred
items.
