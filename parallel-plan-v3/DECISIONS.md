# DECISIONS — locked product & design choices (v3)

Every session reads this first and treats it as settled. Do **not** re-open these debates; if a
task seems to conflict with a decision, follow the decision and note the tension in your final
report. Context: v3 turns PaperMind into a demo-ready collaborative platform (see `PRODUCT.md`
§1–3). Visual rules live in `DESIGN.md`; exact API shapes in `CONTRACTS.md`.

---

## D1. Rebrand = exact boards, pragmatic logo

Adopt the "Paper & Ink" system exactly as specified in `DESIGN.md` (palette, type, components),
replacing "Scholarly Aurora". The owner plans a professional rebrand later, so the logo is a
**typographic recreation** (Playfair wordmark + the provided arch-M SVG) — do not spend effort
on pixel-perfect logo work, and do not add raster/image assets. Token **names** are preserved;
only values and component classes change (this is what makes the rebrand tractable — the app is
already utility-class-driven against semantic tokens).

## D2. Theme model: light default, dark equal citizen, system-aware

- `'system'` is the default preference; explicit `'light'`/`'dark'` override via the header
  ThemeToggle; persisted in `localStorage['papermind_theme']`; FOUC-guarded by the inline
  `index.html` script (DESIGN §2). Light is the canonical marketing look ("paper"), dark is the
  boards' Board A — both must be first-class on every page ("the exact black and white styling").
- Implementation is the `--pm-*` + `@theme inline` indirection (DESIGN §2). No `dark:` variant
  classes — components stay theme-agnostic by only using semantic tokens. A component needing a
  theme-specific value (e.g. the Google button variant) reads `useTheme().resolved`.

## D3. Invite links (the "group-only knowledge" feature)

- Any **Space owner** can mint invite links for that Space (private or public). An invite grants
  plain **membership** (`subject_members` row) — nothing is published, no role column is added.
- Semantics: default expiry **7 days** (owner may choose 1/7/30 days or never); optional max
  uses (default unlimited); **revocable** anytime; multiple concurrent links allowed; tokens are
  `secrets.token_urlsafe(24)` stored **raw** (unique-indexed) so the owner can re-copy existing
  links — acceptable because an invite grants space membership, not account access (contrast:
  password-reset tokens stay hashed).
- Join flow: `/join/:token` shows a preview (space name, owner, member count — never documents)
  to guests AND authed users; guests sign in/register first (`?redirect` round-trip). Accepting
  is idempotent for existing members; the owner "accepting" their own link just redirects. The
  invite URL is `{FRONTEND_BASE_URL}/join/{token}` and the backend returns it pre-built.
- No invite emails, no in-app notification system — the owner copies the link and shares it
  themselves (out of scope by design; keeps v3 shippable).

## D4. Profiles

- Public profile lives at **`/u/:username`** (authenticated users only in v3 — the only
  logged-out surfaces are the auth pages and the landing page; note "public-public profiles" as
  future). It shows: avatar, full name, @username, bio, **GitHub link**, joined date, stats, and
  their **public** spaces (+ recent uploads into public spaces). It must NEVER show email,
  private spaces, or private documents.
- `/profile` keeps its path and becomes the **Account** page (title change only); it gains bio +
  GitHub URL editing (`PATCH /users/me`) and a "View public profile" link. Route renames are
  out of scope.
- GitHub input accepts a full `https://github.com/<handle>[/...]` URL or a bare handle and is
  normalized server-side to `https://github.com/<handle>`; any other host is a 422. Empty
  string clears it. Rendered with `rel="noopener noreferrer nofollow"` + `target="_blank"`.
- Username stays the routing handle exactly as shipped (per-owner slugs, choose-username gate);
  reserved-name rules unchanged. `u`, `space`, `join` must be in the backend reserved-username
  set — Session 2 verifies and adds them if missing (they're now URL namespaces).

## D5. Attribution & activity ("who updated what")

- **`documents.owner_id` IS the uploader** (set from the current user at upload) — attribution
  requires **no new document column**, just a joined `uploaded_by: UserRef` in document
  responses. Rows whose owner was deleted show "Unknown". Session 2 verifies the upload path
  sets it for member uploads (not just space owners) and fixes if not.
- New **`activity_events`** table (Session 0 migration) records space-scoped events with a tight
  registry (CONTRACTS C5): space_created, space_renamed, space_published, space_unpublished,
  document_uploaded, document_deleted, member_joined, member_removed, member_left. No
  invite_created/revoked events (feed is about content & people, not plumbing). Recording is
  **best-effort** (failure to record must never fail the mutation) via the Session-0
  `record_activity` service; Session 2 wires the existing mutation sites, Session 1 wires
  invite-accept (`member_joined`, `via: "invite"`).
- The activity **feed is visible to the space owner + members only** (not community browsers of
  a public space) — it can mention "Only me" documents. Per-document uploader chips, by
  contrast, appear anywhere the document itself is already visible.
- `UserRef` (id, username, full_name, avatar_url — **no email**) is the only user shape allowed
  on shared/public surfaces. `UserSummary` (has email) stays owner-only (member management).

## D6. Universal navigation

- The global `AppHeader` (with Home · Library · Chat · Study links, ThemeToggle, UserMenu)
  appears on **every authenticated page including chat** (compact variant there, context slot
  carrying the space breadcrumb). Auth pages keep `AuthShell`. The chat page's bespoke top bar
  is retired in Session 5; ConversationSidebar/ChatPanel/MaterialsPanel layout is otherwise
  untouched.
- Rule: every page reachable from every page in ≤2 clicks; no page may depend on browser-Back
  as its only exit. The **Ctrl/Cmd+K quick switcher** (Session 5) is client-side only (nav
  targets + loaded spaces + recent conversations) — no new search endpoint in v3.

## D7. `/` becomes dual-mode (landing for guests, dashboard for users)

- The router gains a `meta.open` flag: open routes render for BOTH guests and authed users
  (guard neither bounces guests to /login nor authed users to home). Session 0 implements the
  guard change; `/` and `/join/:token` use it (`/login`+`/register` keep today's authed-bounce).
- `HomePage.vue` becomes a thin switcher: guest → `LandingView` (Session 3), authed →
  `DashboardView` (Session 5; until Session 5 merges, authed users keep the existing hero
  content extracted as the interim view). The username gate must NOT fire for guests on open
  routes (it already requires `isAuthenticated`).

## D8. The Space page

- New route **`/space/:owner/:subjectSlug`** (owner-scoped like chat/study). It is the canonical
  "home of a Space": split layout (left Materials | Activity | About tabs; right DocumentViewer
  preview), header with owner chip, member avatar-stack, visibility badge, and actions (Open
  chat / Study / Upload / Invite / Settings / Subscribe as permitted — PRODUCT §4.8).
- Space resolution uses a **backend resolver** `GET /subjects/by-owner/{username}/{slug}`
  (Session 2, CONTRACTS C3): `200` → the `SubjectResponse`; **403** → private/no-access (the
  Space page shows the invite/lock card "Ask the owner for an invite link"); **404** → not
  found. This replaces client-side owner+slug matching and scales past the caller's own space
  lists — a public space the caller neither owns nor subscribes to still resolves. Chat/study
  URLs are unchanged in v3 (they still resolve client-side); only the new Space page uses the
  resolver.
- Library cards now navigate here (not to chat); chat's breadcrumb links here; "Open chat" goes
  to `/chat/:owner/:slug`. The split divider reuses the new `SplitPane` primitive (Session 0) —
  chat's existing inline divider is NOT refactored in v3.

## D9. UI & code conventions (carried from v2, still binding)

Build dialogs on `AppModal`, destructive confirms on `ConfirmModal`, inputs on `FormField`,
outcomes on `useToast`; new shared components live in `frontend/src/components/ui/`; additive
edits to `services.ts`/`types/index.ts` go in clearly-commented per-session regions; user-visible
terminology says "Space" while code identifiers stay `subject*`; backend HTTPException detail
strings are user-facing copy. All-new UI must satisfy DESIGN §10 contrast rules and the §13
dual-theme checklist. Migrations: **Session 0 only** — any other session hitting a schema need
STOPS that sub-task and reports it.

## D10. Scope discipline

Build only what PRODUCT §3–4 specifies. Explicit non-goals: PRODUCT §7 (billing, orgs, SSO,
roles, presence/editing, avatar upload, invite emails, moderation, i18n, analytics, public API).
Where the business framing (PRODUCT §6) suggests future work, leave a `// FUTURE:` note instead
of building it. "Keep the big-company pitch in mind" means choosing the more credible/polished
option **within scope**, not adding scope.
