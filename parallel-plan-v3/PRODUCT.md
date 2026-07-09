# PRODUCT — vision, page-by-page spec, and business framing (v3)

Read this to understand **why** v3 builds what it builds and **what belongs on every page**.
Sessions implement the pages assigned to them exactly as specified here (visual language in
`DESIGN.md`, locked choices in `DECISIONS.md`, API shapes in `CONTRACTS.md`). If a page detail is
missing here, choose the option consistent with the North Star below and note it in your report.

---

## 1. North Star

**PaperMind is the collaborative knowledge platform for students who learn together.**
A group uploads its materials into shared Knowledge Spaces, chats with them (RAG with citations),
and studies from them (guides/quizzes/flashcards). The tagline (from the brand boards):

> *"The greatest platform for multiple students learning together."*

Four value pillars (verbatim from the brand boards — use on the landing page and empty states):

| Pillar | Copy |
|---|---|
| **Learn Together** | Collaborate and grow with your peers. |
| **Share Knowledge** | Exchange ideas and help each other. |
| **Stay Focused** | Tools that keep your learning on track. |
| **Achieve More** | Together, there are no limits. |

**Ambition (owner's words):** this product may be pitched to large companies (Google/Gemini,
Anthropic/Claude, GitHub), sold as a monthly-subscription SaaS, and/or partnered with
universities. v3 does NOT build billing or enterprise features — v3 makes the product
**demo-ready and growth-capable**: a brandable, navigable, multi-user product with an invite
growth loop, public identity (profiles), and visible collaboration (attribution). Every design
decision should survive the question *"would this look credible in a partner demo or a campus
pilot?"*

## 2. Personas

- **Ana, the study-group organizer** (primary): creates a Space per course, invites 4 friends
  with a link, uploads lecture PDFs, expects to see who added what.
- **Marko, the invited friend**: clicks an invite link on his phone, signs in with Google, lands
  in the Space, asks the chat a question before the midterm.
- **The community browser**: finds public Spaces, subscribes, consumes; may convert to organizer.
- **The evaluator** (future buyer: professor, university IT, partner PM): clicks around for 10
  minutes; judges polish, navigation, privacy story, and the brand.
- **The developer-partner** (future): wants API access / an education showcase. Not served in v3;
  see §6.

## 3. v3 pillars (mapping the owner's four requests)

1. **Invite links** → private "group-only knowledge" becomes real: any Space owner can mint a
   link; friends join as members without the Space ever being public.
2. **Identity & attribution** → public user profiles (`/u/:username`, with GitHub link), and
   "who uploaded/changed what" visible on materials (avatar chips) plus a Space activity feed.
3. **Rebrand** → the exact dark + light ("black and white") styling from the brand boards,
   applied app-wide with a theme toggle. Typographic logo recreation (full rebrand comes later,
   so no pixel-perfect logo work).
4. **Universal navigation** → global nav on every page **including chat** (today's dead end),
   plus a Ctrl+K quick switcher. From anywhere, reach anywhere in ≤2 clicks.
5. *(planner's additions that the above imply)* → a real **Space page** (the split-screen
   materials + preview screen the owner described), a **public landing page** for logged-out
   visitors, and an authed **Home dashboard** worth returning to.

## 4. Page-by-page specification

Conventions: every page uses the global shell (`AppHeader` with nav + UserMenu + theme toggle)
except auth pages (`AuthShell`) — chat now uses the shell too (compact variant). Every page has a
loading state, an error state (toast or banner per DESIGN §9), and a designed empty state. Every
page sets `meta.title`.

### 4.1 Landing — `/` (guest) — NEW (Session 3)
Purpose: convert a visitor; look fundable.
- **Hero**: BrandMark large, tagline, subline (one sentence: shared Spaces + cited AI chat +
  study tools), primary CTA "Get started — it's free" → `/register`, secondary "Sign in".
- **Value props row**: the four pillars (§1) as icon tiles (DESIGN §8.7).
- **Product glimpse**: a stylized CSS/SVG mock of the chat-with-citations UI (no screenshots, no
  external images), plus a "Study Group — N members" chip echoing the boards.
- **How it works** (3 steps): Create a space → Invite your friends → Chat & study together.
- **Footer**: brand, © year, links (GitHub repo optional, "Sign in", "Create account").
- States: none (static). Guests only — authed users hitting `/` get the Home dashboard (§4.6).
- No fake numbers (no "10k students"), no pricing page yet.

### 4.2 Sign in — `/login` (exists; restyle Session 3)
Email+password, Google button (flag-gated as today), forgot-password link, link to register.
On-brand AuthShell (cream/ink or dark per theme). Preserves `?redirect` (invite flow lands here).

### 4.3 Create account — `/register` (exists; restyle Session 3)
As today (email, username, name, password+confirm, Google). Copy references the value pillars.

### 4.4 Forgot / Reset password (exist; restyle Session 3)
No functional change; on-brand.

### 4.5 Choose a username — `/choose-username` (exists; restyle Session 3)
As today. Copy explains the handle powers profile + space URLs (`/u/you`, `/space/you/...`).

### 4.6 Home dashboard — `/` (authed) — REBUILT (Session 5)
Purpose: daily start screen; answer "where was I?".
- Greeting ("Good evening, Ana") + date; quick actions: **New space**, **Upload material**
  (→ library picker), **Start chatting**.
- **Recent conversations** (top 5 from `chatApi.listAllConversations`, title + space + relative
  time, click → chat).
- **Your spaces** (cards, most recent 6, member/doc counts, → Space page) + "All spaces →"
  (Library).
- Empty state (new user): friendly onboarding card — "Create your first space", "Join with an
  invite link?" hint, pillars iconography.

### 4.7 Library — `/library` (exists; restyle Session 3)
As today (search/filter/sort; Your private / Your public / Community groups) with two changes:
**cards navigate to the Space page** (not chat), and each card shows the owner `UserChip`
(avatar + username → profile) plus doc/member counts. Publish/subscribe actions unchanged.

### 4.8 Space page — `/space/:owner/:subjectSlug` — NEW (Session 4). *The owner's "dedicated
screen for the subjects, with document preview, split screen like the chat".*
- **Header row**: Space name (Playfair), owner UserChip, visibility badge (Private / Public),
  member avatar stack (first 5 + "+N"), actions: **Open chat** (primary), **Study**, **Upload**
  (members), **Invite** (owner → invite modal, Session 1), **Settings** (owner), Subscribe/Add
  to library (community viewer).
- **Split layout** (SplitPane, like chat): LEFT = tabs **Materials** | **Activity** | **About**.
  - *Materials*: folder tree + documents; every document row shows name, pages, status chip,
    and the uploader `UserChip` ("who added this") + relative date. Click → preview on the
    right. Row actions (member/owner as permitted): move, delete, re-ingest.
  - *Activity*: the Space feed (`GET /subjects/{id}/activity`, members only): "Marko uploaded
    lecture-3.pdf · 2h ago" with actor avatars. Community non-members see a lock hint instead.
  - *About*: description, created date, owner chip, member count, public/private explanation.
- RIGHT = **document preview pane**: the existing `DocumentViewer` (PDF pages / image /
  markdown / text). Empty state: "Select a material to preview". Toolbar: open full / download /
  **Ask in chat** (deep-links `/chat/:owner/:slug` and opens that doc's context).
- States: not-found (404 card), private-space-no-access (lock card with "Ask the owner for an
  invite link"), loading skeletons.
- Library cards, chat breadcrumb, profile space lists, and invite-accept all land here.

### 4.9 Chat — `/chat`, `/chat/:owner/:subjectSlug` (exists; Session 5 adds global nav)
Keep the 3-pane layout (ConversationSidebar | ChatPanel | MaterialsPanel/viewer). Changes:
- Replace the bespoke top bar with the **global `AppHeader` in `compact` variant** (nav links
  Home/Library/Chat/Study + UserMenu + theme toggle), with the space-context breadcrumb moving
  into the compact header's context slot (Space name → links to the Space page).
- Materials rows in the right panel show uploader micro-avatars (attribution, Session 5).
- Everything else (SSE streaming, citations, upload modal, needs-key flow) unchanged.

### 4.10 Study — `/study/:owner?/:subjectSlug?` (exists; restyle Session 3)
As today (Guides/Quizzes/Flashcards tabs). On-brand tabs/cards; subject switcher becomes a
brand select; link to the Space page from the header.

### 4.11 Public profile — `/u/:username` — NEW (Session 2). *The owner's "dedicated screen for
user profiles, what they posted and everything".*
- **Identity card**: large avatar, full name (Playfair), @username, bio, **GitHub link**
  (icon + handle, opens in new tab, `rel="noopener noreferrer nofollow"`), "Joined March 2026".
- **Stats row**: public spaces · shared documents (counts from the API; no vanity metrics).
- **Public spaces** (cards → Space page). Only `is_global` spaces they own — never private ones.
- **Shared materials** (optional list): recent documents they uploaded into public spaces
  (name + space + date). Empty states for both sections.
- If viewing yourself: "Edit profile" button → Account page. 404 page for unknown usernames.
- Every `UserChip` in the app (library cards, materials attribution, activity, members) links
  here. Never show email on this page.

### 4.12 Account — `/profile` (exists; Session 2 extends, Session 3 restyles)
Rename title to **Account** (route/path unchanged). Sections: Account (avatar, name, email,
username edit) + **new Profile block**: bio (500 chars) and **GitHub URL** field (validated,
normalized; help text "shown on your public profile") + "View public profile →" link; Gemini
API key (unchanged); My spaces & sharing (unchanged; Session 1 adds the Invite-link manager to
each owned space row).

### 4.13 Join a space — `/join/:token` — NEW (Session 1)
The invite landing page. Public route.
- Shows the invite preview (`GET /invites/{token}`): space name, owner chip, member count —
  never documents. Card copy: "**Ana** invited you to join **Linear Algebra**".
- Guest: "Sign in to join" / "Create account" (both carry `?redirect=/join/<token>`).
- Authed: **Join space** button → accept → toast → redirect to the Space page. Already a
  member → "You're already in" → Open space. Invalid/expired/revoked/full → clear error card
  with "Ask for a new link".

### 4.14 Not found — 404 (exists; restyle Session 3)
On-brand; links: Home, Library. Also used for unknown profiles/spaces.

### 4.15 Global navigation (Session 0 builds, Session 5 completes) — *the owner's "from every
page the user should be able to go anywhere"*
- `AppHeader` on every non-auth page (chat included, compact): BrandMark → Home; links
  **Home · Library · Chat · Study**; right side: **theme toggle**, `UserMenu` (avatar, name,
  Account, *your public profile*, log out). Active link styled per DESIGN §8.6.
- **Quick switcher (Ctrl/Cmd+K)** (Session 5): fuzzy list over nav targets, your spaces, and
  recent conversations; Enter navigates. Client-side only.
- Rule: no page may rely on the browser Back button as its only exit.

## 5. Golden demo path (what a partner/professor sees in 5 minutes)

Landing → Sign in with Google → Home dashboard → create "Linear Algebra" space → upload 2 PDFs
(watch status chips) → copy invite link → (second account) open link, join, upload 1 file →
(first account) Space page shows both uploaders' avatars + activity feed → open chat, ask a
question, get a cited answer → click the citation (preview) → Study tab, generate a quiz →
toggle dark mode → visit the friend's profile (GitHub link). Session 6 verifies this exact path
end-to-end. Every session should keep this path unbreakable.

## 6. Business framing (context, NOT v3 scope)

What v3 deliberately enables, and what is deferred. **Do not build deferred items**; where noted,
leave the extension point.

- **SaaS tiers (deferred)**: likely Free (students) / Pro (power users, larger uploads) / Team
  (class/группа) / Campus (university license). v3 hook: keep per-user quotas out of code paths
  but centralize upload size/type checks (already in settings) so limits can become per-plan
  later. No Stripe, no plans table, no feature flags in v3.
- **University pilots (deferred)**: would need orgs/roster import, SSO (SAML/OIDC), moderation
  & content review, accessibility conformance, data-retention story. v3 hooks: invite links are
  revocable + expiring (safe for classroom use); activity feed = audit-lite; AA contrast per
  DESIGN §10; self-hosted fonts (no third-party font CDN calls).
- **Model-provider partnerships (Gemini/Claude showcases) (deferred)**: v3 keeps the
  bring-your-own-Gemini-key model. Extension point: the LLM/embedding calls stay behind the
  existing service seams — do not scatter new direct SDK calls outside them.
- **GitHub angle**: profiles get GitHub links (v3, cheap credibility with the developer
  audience); GitHub OAuth sign-in and Student-Pack style distribution are deferred.
- **Metrics (deferred)**: no analytics vendor in v3. The activity_events table doubles as
  first-party usage signal if needed later.

## 7. Non-goals for v3 (hard list)

Billing/subscriptions · organizations/teams · SSO/SAML · roles beyond owner/member · real-time
presence/collaborative editing/whiteboards · custom avatar upload · email sending for invites
(link sharing is manual by design) · moderation tooling · i18n · mobile apps · public API/keys ·
analytics SDKs · renaming code identifiers `subject*` → `space*` (user-visible strings only,
same rule as v2).
