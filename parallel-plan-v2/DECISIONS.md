# DECISIONS — locked product & design choices

Every session reads this first and treats it as settled. Do **not** re-open these debates; if a
task seems to conflict with a decision here, follow the decision and note the tension in your
final report.

Context for all decisions: PaperMind is pivoting from a solo "chat with your PDFs" tool toward a
**collaborative knowledge platform for students** — sharing files, (later) editing them together,
whiteboards/drawboards, etc. When a design is ambiguous, prefer the option that scales to
multi-user collaboration and keeps the app easy to use. We are **not** building collaboration
features now (no editing, no boards) — we are only making choices that don't paint us into a
corner later.

---

## D1. Terminology: "Subject" → "Space"

User-facing, a knowledge collection is a **Space** (full label "Knowledge Space"). Rationale:
"Subject" reads as a single academic topic owned by one student; "Space" (cf. Notion/Slack/Discord)
reads as a shared container that can hold heterogeneous materials and, later, boards and
collaborative docs — which is the product direction. Rejected: "Notebook" (too solo), "Collection"
(too passive/read-only), "Course" (too rigidly academic), "Workspace" (too corporate).

**Scope of the rename — user-visible strings ONLY.**
- Change: page copy, headings, buttons, empty states, modal titles, toasts, and **backend
  `HTTPException` detail strings** that surface in the UI (they render via `ApiError.message`).
- Do **NOT** change: model/table names (`Subject`, `subjects`, `subject_members`), Python/TS
  identifiers, API paths (`/api/v1/subjects/...`), route param names (`:subjectSlug`), Pinia store
  names (`materials`), or field names (`subject_id`). Renaming code/DB/routes is explicitly out of
  scope — it's a large, risky churn with no user benefit right now.
- The frontend `Subject` TS interface keeps its name; we're renaming words on screen, not types.
- Nav label "Library" stays "Library" (the page *of* spaces); within it we say "Spaces".

Canonical phrasings: "Create a space", "Your spaces", "Community spaces", "Publish to community",
"Add to my library", "Members", "No spaces yet". Owner of a space is its "owner".

## D2. Visibility & publishing model

**Any authenticated user may publish their own space to the community.** We are **removing** the
admin-only gate on `is_global` (it blocked the entire sharing premise — a student cannot share
knowledge if only admins can publish). This is a deliberate reversal of the v1 hardening decision,
justified by the product pivot.

- `ensure_can_set_global` (`backend/app/services/access.py:249`) is changed so **owners may set
  `is_global` on their own space/document**; `is_admin` is no longer required. (Session 0 makes
  this change so all of Wave 1 builds on it.) Admins retain their other powers (delete any space,
  reingest any doc, list users).
- Publishing remains **owner-only** (you can only publish a space you own), and only ever a
  positive, reversible action. Moderation/spam handling is deferred (note in README as a known
  gap); mitigations in place: community view is opt-in to browse, and only owners publish their
  own content.

**Per-document visibility inside a public space (new in Session 3).** A Space that is public
(`is_global=true`) may contain documents the owner does NOT want the world to see (personal notes).
So document visibility is meaningful and independent:
- In a **private** space: all documents are private; the upload visibility control is hidden/N-A.
- In a **public** space: each document is either **Shared** (`is_global=true`, visible to the
  community and usable by community members' chats) or **Only me** (`is_global=false`, visible only
  to the owner and explicitly-added members — NOT the public).
- This must be enforced in BOTH document listing and RAG retrieval (a community member chatting a
  public space must never retrieve an "Only me" document). Session 3 owns this; see CONTRACTS
  `visible_document_ids`.
- **Default at upload = "Only me"** (private-by-default is the safe, expected choice). The user
  chooses explicitly per upload batch; we never silently publish. This kills the current
  session-wide `uploadIsGlobal` checkbox + the misleading "New uploads visible to everyone" notice.

Membership semantics are unchanged: `subject_members` = "people with access" (owner-added members
and community subscribers share the table; owner is not a row). Do not add a role column now.

## D3. Google sign-in

Use **Google Identity Services (GIS) — the ID-token ("Sign in with Google" button) flow**, not the
OAuth redirect/code flow. Simplest correct approach, no refresh tokens, no callback routes:
1. Frontend renders Google's button (loaded from `https://accounts.google.com/gsi/client`) using
   `VITE_GOOGLE_CLIENT_ID`. On success it receives a **Google ID token (JWT credential)**.
2. Frontend POSTs `{credential}` to `POST /api/v1/auth/google`.
3. Backend verifies the credential with `google.oauth2.id_token.verify_oauth2_token(...,
   GOOGLE_CLIENT_ID)` (library `google-auth`), extracts `sub`, `email`, `email_verified`, `name`,
   `picture`.
4. **Account resolution:** if a user with that `google_id` exists → log in. Else if a user with
   that `email` exists → **link** (set `google_id`, fill `avatar_url`/`full_name` if empty) and log
   in. Else **create** a new user (`google_id`, `email`, `full_name`, `avatar_url`, `hashed_password
   = NULL`). Return our own app JWT (same `Token` shape as password login).
5. Linking by email is safe because Google asserts `email_verified` (reject the credential if
   `email_verified` is false).

Schema (Session 0's migration): `users.google_id VARCHAR(255) UNIQUE NULL`, `users.avatar_url
VARCHAR(1024) NULL`, and **`users.hashed_password` becomes NULLABLE** (Google-only users have no
password). `authenticate_user` must reject password login for a null-hash user cleanly (treat as
invalid credentials, never crash `verify_password`).

Config: backend `GOOGLE_CLIENT_ID` (optional; if unset, `/auth/google` returns 503 "Google sign-in
is not configured" and the frontend hides the button when `VITE_GOOGLE_CLIENT_ID` is empty).
Graceful degradation is required so the app still runs with zero Google setup.

If `google-auth` cannot be installed/verified in the environment, Session 1 still ships the
endpoint + wiring and documents the manual verification gap — it must not block on external creds.

## D4. Avatars

Add `avatar_url` to the `User` model, `/users/me` (`UserProfile`), and the frontend `User` type.
A new **`UserAvatar.vue`** primitive (Session 0) renders an `<img>` when `avatar_url` is set, else
the existing initial (`userInitial`) on the gradient circle. Sizes via a `size` prop
(`sm`/`md`/`lg`). Used:
- Top-right of every shell (default header now; chat header gets one in Session 4).
- Next to **user** messages in chat (Instagram-style), assistant keeps the sparkles mark
  (Session 4).
Custom avatar upload is out of scope now (Google users get Google's picture; password users get
initials). Note as a future enhancement.

## D5. Gemini API-key reveal

The settings page gets a standard show/hide eye toggle. Because the key is stored with a
**reversible** Fernet cipher, the backend can return it to its owner on demand. Add
`GET /api/v1/users/me/gemini-key` returning `{api_key: string | null}` (owner-only, decrypts;
returns null if unset or undecryptable). The eye toggle **lazily** fetches the plaintext on first
reveal (don't hold plaintext in page state longer than needed; refetch per reveal). Update the
settings copy: drop "never shown again"; say the key is stored encrypted and can be revealed to you.
This is an intentional, documented reversal of the "never shown" stance because the user asked for
a reveal toggle and it's the user's own key over an authenticated channel.

## D6. Chat redesign shape (Session 4)

- **Left sidebar = global conversation list** (ChatGPT-style): all of the user's conversations
  across all spaces, newest-first, grouped by recency ("Today" / "Previous 7 days" / "Older"), with
  a search box, a "New chat" button, and per-row rename/delete. Collapsible; width persisted to
  localStorage. Each row shows the conversation title + a small space-name subtitle. Needs a new
  `GET /api/v1/chat/conversations` endpoint (see CONTRACTS) — a query, not a migration.
- "Closable and reopenable with persistent history": closing a chat = leaving it (it stays in the
  sidebar list, reopen anytime); deleting removes it. History already persists server-side.
- **Space/material context** moves to a right-hand **materials panel** with a prominent
  **"Add material"** button (opens Session 3's `UploadModal`) replacing the uploads notice. The
  active space is shown in a header breadcrumb with a switcher.
- Messages get: user **avatar** (D4), **timestamp**, **copy** button, and **retry** on a
  failed/errored assistant turn.
- **Persistence fix:** the user message must be committed immediately (not only after the full
  stream), and partial assistant output should be persisted on abort/stream-drop, so stopping or a
  network blip never makes a turn vanish on reload. Session 4 owns the backend chat changes.

## D6a. Three app shells — keep them coherent

The app has three shells: default header (`AppHeader`), the chat page's bespoke header, and
`AuthShell`. Any nav/identity change (avatar, user menu) must be applied to the default header
(Session 0/1) and the chat header (Session 4). Don't try to unify the three shells now.

## D7. Multi-format support (Session 3)

Accept **PDF, Markdown (.md), plain text (.txt), and images (.png/.jpg/.jpeg/.webp)**. Add a
`documents.file_type` column: one of `pdf | markdown | text | image` (Session 0's migration adds it,
default `'pdf'`, backfilled for existing rows). Ingestion uses a **per-format strategy** injected
into the already-parameterized `IngestionPipeline(renderer=, chunker=)`:
- **pdf** — unchanged (PyMuPDF render → VisionChunker per page).
- **text / markdown** — no rendering, no vision: read the file, chunk by headings/size, `chunk_type
  = 'text'`, `page_number = 0`, `total_pages = 1`; embed straight through. Markdown keeps heading
  structure as `section_title`.
- **image** — no rendering: feed the raw bytes to VisionChunker with a **parameterized mime type**
  (fix the hardcoded `image/png` at `vision_chunker.py:200`); `page_number = 0`, `total_pages = 1`.
Serving: `serve_document_file` returns the correct media type per `file_type`; the page-image
endpoint applies only to PDFs (guard others). Citations for non-paginated formats reference "page 1"
/ the whole document; keep `page_number` semantics (0-based, `+1` for display) — non-paginated docs
just always use 0. The document **viewer** (frontend) renders four families: PDF (as today), image
(`<img>`), markdown (rendered), text (preformatted).

## D8. UI conventions going forward

- **Keep the dark "Scholarly Aurora" theme.** No light mode / theme toggle now (large, orthogonal;
  note as future). All tokens stay centralized in `frontend/src/assets/main.css`.
- **Introduce a toast system (Session 0)** for transient success/failure feedback — the app
  currently has only inline `AlertBanner`. New primitive `useToast()` + `<ToastHost>` mounted once
  in `App.vue`. Inline banners stay for form-level validation; toasts are for action outcomes
  (published, deleted, saved, "couldn't reach server"). Later sessions prefer toasts for mutation
  outcomes.
- **Reuse existing primitives**: build every new dialog on `AppModal.vue` (focus trap/Esc/backdrop);
  build every destructive confirm on `ConfirmModal.vue`; use `FormField.vue` for inputs (Session 0
  adds an `error` prop + `aria-invalid`/`aria-describedby` so 422s can attach to fields). Do not
  introduce a second modal pattern (the hand-rolled `GenerateModal` gets migrated, not copied).
- **New shared components live in `frontend/src/components/ui/`** and are owned by Session 0 unless
  noted; later sessions consume them.
- Prefer small, additive edits to `services.ts` / `types/index.ts` in clearly-commented regions so
  parallel merges stay trivial.

## D9. Scope discipline

Build only what the four request parts + audit require. Do **not** start collaboration features
(real-time editing, boards, presence), custom avatar upload, light mode, or a full design-system
rewrite. Where the pivot suggests future work, leave a `// FUTURE:` note and list it in the final
report. "Make decisions in the collaboration direction" means *choosing* the forward-compatible
option among those already in scope — not adding new scope.
