# CONTRACTS — exact shapes for everything new or changed

Parallel sessions build against these without coordinating. If reality forces a deviation, the
deviating session updates THIS file in its branch and flags it loudly in its final report so the
merge and downstream sessions catch it. Owner of each contract is noted; other sessions consume.

All paths are under `settings.api_v1_prefix` (conventionally `/api/v1`). Error bodies are FastAPI
default `{"detail": "<string>"}` unless noted. Existing shapes not listed here are unchanged.

---

## C1. Schema / migration (Session 0 — the ONLY migration)

Alembic revision chaining from head `e5b9c3f1a8d2`, message `add identity + document file_type`:

- `users.google_id` — `VARCHAR(255)`, **nullable**, **unique** (unique index
  `ix_users_google_id`). Google `sub`.
- `users.avatar_url` — `VARCHAR(1024)`, nullable.
- `users.hashed_password` — **ALTER to nullable** (`nullable=True`). Downgrade sets it back
  non-null (safe: downgrade path only for dev).
- `documents.file_type` — `VARCHAR(20)`, `NOT NULL`, `server_default='pdf'` (backfills existing
  rows to `'pdf'`). App-level allowed values: `pdf|markdown|text|image`.

Model edits accompany the migration: `backend/app/models/user.py` (add `google_id`, `avatar_url`;
make `hashed_password` `nullable=True`), `backend/app/models/document.py` (add `file_type` with a
constants block like the existing `IngestionStatus`: `FileType.PDF/MARKDOWN/TEXT/IMAGE`).
`Base.metadata.create_all` used by tests must reflect these so the test DB matches.

## C2. Auth: Google sign-in (Session 1, endpoint + models depend on C1)

`POST /auth/google` — unauthenticated, rate limit `LOGIN_RATE_LIMIT` (10/min).
- Request: `GoogleAuthRequest { credential: str }` (Google ID token JWT). `min_length=1`.
- Success `200`: `Token { access_token: str, token_type: "bearer" }` — identical to password login,
  so the frontend reuses the same post-login path.
- Errors: `401` "Invalid Google credential" (verification/`email_verified` failure); `503`
  "Google sign-in is not configured" when `settings.google_client_id` is empty.
- Verification uses `google.oauth2.id_token.verify_oauth2_token(credential,
  google.auth.transport.requests.Request(), settings.google_client_id)`. Reject if
  `idinfo.get("email_verified")` is not truthy. `google_id = idinfo["sub"]`.
- Account resolution per DECISIONS D3 (by `google_id`, else link by `email`, else create).
  New service fn `authenticate_google_user(session, idinfo) -> User` in
  `backend/app/services/auth.py`.

Config additions (`backend/app/core/config.py`, `_env_optional`): `google_client_id: str` (default
`""`). Document in `backend/.env.example`. Frontend `.env`/`.env.example`: `VITE_GOOGLE_CLIENT_ID`.

`requirements.txt`: add `google-auth==2.35.0` (pin; verify a compatible version exists — adjust if
needed and note it).

## C3. Users: profile + Gemini-key reveal (Session 0 adds avatar_url to profile; Session 1 adds reveal)

`UserProfile` (`backend/app/schemas/user.py`) gains `avatar_url: str | None`. `/users/me` returns
it. Frontend `User` type (`frontend/src/types/index.ts`) gains `avatar_url: string | null`.
(Session 0 does this so avatars work app-wide immediately.)

`GET /users/me/gemini-key` — auth required (Session 1).
- Success `200`: `GeminiKeyReveal { api_key: str | null }` (decrypted; null if unset/undecryptable).
- Frontend `usersApi.getGeminiKey(): Promise<{ api_key: string | null }>`.

(Existing `PUT`/`DELETE /users/me/gemini-key` unchanged; `GeminiKeyStatus { has_gemini_key }` stays.)

## C4. Subjects/Spaces: publishing opened + validation + N+1 (Session 0 opens gate; Session 2 rest)

- **Session 0**: `ensure_can_set_global(user, is_global)` in `backend/app/services/access.py:249`
  no longer requires admin — any user may set global on content they own (owner-check stays in the
  callers, which already run `require_subject_owner`/upload access). Update/relax the related test
  in `backend/tests/services/test_access.py` and any subject/document tests asserting the 403.
- **Session 2** (validation caps, additive to schemas): `name` →
  `min_length=1, max_length=200, strip_whitespace=True`; `slug` → `max_length=200` + format
  validator (`^[a-z0-9-]+$`); `description` → `max_length=2000`. Keeps DB `String(255)` safe.
  **DEVIATION (Session 2):** these caps are applied on the INPUT schemas
  (`SubjectCreate`/`SubjectUpdate`) via `Annotated[str, StringConstraints(...)]`, **not** on
  `SubjectBase`. Reason: `SubjectResponse` also inherits `SubjectBase`; a `max_length=200` there
  would make the response model REJECT any pre-existing row longer than 200 (DB allows 255) and
  500 the list endpoints. Constraining only the request bodies gives the same protection (those
  are the only place these fields are written) while keeping reads permissive. `slug` is capped on
  `SubjectCreate` only (`SubjectUpdate` has no `slug` — slugs are immutable). Wire shape of
  `SubjectResponse` is unchanged.
- **Session 2** (N+1 fix): `list_public_subjects` (`backend/app/api/v1/routers/subjects.py:161`)
  computes `member_count` per-subject via `await _member_count(...)`; replace with the single
  grouped-subquery approach already used by `list_subjects` (`subjects.py:94-103`).
- Response shapes (`SubjectResponse`, TS `Subject`) are **unchanged** — no new fields. The redesign
  is presentational + filtering, client-side over the existing `list()` + `listPublic()` data.

## C5. Documents: multi-format upload + per-doc visibility (Session 3; depends on C1 file_type)

Upload `POST /subjects/{subject_id}/documents` (multipart) — extended:
- Accepts extensions: `.pdf .md .markdown .txt .png .jpg .jpeg .webp` (case-insensitive) → maps to
  `file_type`. Unknown → `400` "Unsupported file type. Allowed: PDF, Markdown, TXT, PNG, JPG, WebP".
- Per-format **magic-byte** validation in `_stream_upload_to_disk` (parameterize the current
  `%PDF-` check): pdf `%PDF-`; png `\x89PNG\r\n\x1a\n`; jpg `\xFF\xD8\xFF`; webp `RIFF....WEBP`;
  text/markdown skip magic (UTF-8 decodability check instead — reject invalid UTF-8 with `422`).
  Keep the size limit (`413`) and empty-file `422`.
- Stored filename: `UPLOAD_DIR/{subject_id}/{uuid4().hex}{ext}` (preserve real extension).
- `is_global` Form field semantics per DECISIONS D2: only honored when the parent space is public;
  in a private space force `False`. Still runs `ensure_can_set_global` (now owner-allowed).
- Page-count/`total_pages`: pdf as today; non-pdf `total_pages=1`, `page_count=1`, skip the PyMuPDF
  page probe. `202` response unchanged shape.
- `DocumentResponse` / TS `DocumentInfo` gain `file_type: 'pdf'|'markdown'|'text'|'image'`.

Serving:
- `GET /documents/{id}/file` — `media_type` per `file_type` (`application/pdf`, `text/markdown`,
  `text/plain; charset=utf-8`, `image/png|jpeg|webp`). For text/markdown the frontend viewer reads
  it as text; keep it an inline (not attachment) response.
- `GET /documents/{id}/pages/{n}/image` — **PDF only**; for non-pdf return `400` "Page images are
  only available for PDF documents" (viewer won't call it for other types).

Retrieval visibility (Session 3, `backend/app/services/access.py` + retriever wiring):
- New helper `visible_document_ids(session, subject, user_id) -> list[int] | None`. **DEVIATION
  (Session 3, shipped):** takes `user_id: int | None` rather than a full `User` — the RAG agent
  only carries the id and the owner/membership checks need nothing more. It returns `None` as a
  sentinel meaning "unrestricted — every document is visible" (owner OR explicit member), else an
  explicit id list: for a non-member/non-owner of a public space, ONLY `is_global=true` docs
  (possibly `[]`). Returning `None` composes directly with the retriever (which reads `None` as
  "whole subject").
- `document_accessible` keeps its unchanged by-id rule; the LISTING (`list_documents`) and the RAG
  retriever's candidate set are filtered so a community member never lists/retrieves an "Only me"
  doc in a public space. Wired into `HybridRetriever.search(...)` by `agent.py`, which intersects
  the folder scope with the visibility scope (`_intersect_scopes`) and passes the result as
  `document_ids` (retriever itself unchanged).
- `list_documents` (`GET /subjects/{id}/documents`) filters to visible docs for the requester.
- **KNOWN RESIDUAL (for Session 6 security):** the direct-fetch path
  `GET /documents/{id}/file` still uses `document_accessible`, which returns true for ANY doc in a
  public space (its `subject_accessible` fallback is satisfied by `subject.is_global`). So a
  non-member who knows an id could still fetch an "Only me" doc's raw bytes by id. This
  matches the contract's explicit scope (enforce on LIST + RETRIEVAL, keep `document_accessible`),
  but Session 6 should tighten the non-global-doc fallback to require actual ownership/membership.

## C6. Chat: global conversation list (Session 4; query only, no migration)

`GET /chat/conversations` — auth required, returns the caller's conversations across all spaces,
newest-first (by latest activity), `limit` default 100.
- Response: `list[ConversationSummary]` where
  `ConversationSummary { id: int, subject_id: int, subject_name: str, title: str | null,
  created_at: str, updated_at: str }`. `updated_at` = max(message.created_at) or conversation
  `created_at` if empty. (Add `updated_at` derivation in the query; no column needed — compute via
  a correlated subquery / join on messages. If a real column is unavoidable, STOP and report — a
  migration is Session-0-only.)
- Frontend: `chatApi.listAllConversations(): Promise<ConversationSummary[]>`; TS type
  `ConversationSummary` added to `types/index.ts`; chat store holds a global list for the sidebar.

Persistence fix (Session 4, `backend/app/services/agents/rag_chat/agent.py`): commit the user
message before streaming; persist partial assistant content if the stream is aborted/errors, so
`GET /chat/conversations/{id}` never loses a turn. Keep the SSE protocol (`meta/delta/sources/
done/error`) exactly.

## C7. Frontend shared primitives (Session 0 — others consume)

- `frontend/src/components/ui/UserAvatar.vue` — props `{ user?: {full_name, email, avatar_url},
  size?: 'sm'|'md'|'lg' }`. Renders `<img :src="avatar_url" :alt="name">` when present, else the
  `userInitial` gradient circle. No emits.
- Toast system: `frontend/src/composables/useToast.ts` exporting `useToast()` with
  `toast.success(msg)`, `toast.error(msg)`, `toast.info(msg)` (auto-dismiss ~4s, manual close),
  backed by a tiny Pinia store or module-level reactive queue; `frontend/src/components/ui/
  ToastHost.vue` mounted once in `App.vue`. `role="status"`/`aria-live="polite"`.
- `frontend/src/components/layout/UserMenu.vue` — extracted from `AppHeader.vue:116-176` (avatar
  button + dropdown), now using `UserAvatar`, with Esc-to-close + focus management. `AppHeader`
  renders `<UserMenu>`. Session 4 reuses `<UserMenu>` in the chat header.
- `FormField.vue` gains optional `error?: string`; when set, adds `aria-invalid="true"`,
  `aria-describedby` to an error `<p>`, and error styling. Backward compatible (no error → today's
  behavior). `hint` gets wired to `aria-describedby` too.
- Per-route page titles: a router `afterEach` in `frontend/src/router/index.ts` sets
  `document.title = \`${meta.title} · PaperMind\`` from a new `meta.title` on each route (add titles
  to all routes). Consumers just set `meta.title` on any new route.

## C8. Frontend `types/index.ts` additions (by owner)

- Session 0: `User.avatar_url: string | null`.
- Session 1: `GoogleAuthRequest`? (not needed client-side beyond the credential string).
- Session 3: `DocumentInfo.file_type: 'pdf'|'markdown'|'text'|'image'`; a `FileType` union.
- Session 4: `ConversationSummary` (C6).
Each session appends its interfaces in a clearly-commented block to keep merges trivial.

## C9. Non-goals / explicitly unchanged

- SSE event protocol, JWT shape (`sub=user.id`), embedding dim (1024), `subject_members` schema,
  study endpoints, folder endpoints, rate-limit values (except `/auth/google` reuses login limit).
- No route-path renames, no store renames, no new migrations outside Session 0.
