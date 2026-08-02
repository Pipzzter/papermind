/**
 * Auth, Users, Subjects, Documents & Chat API
 */

import { api, streamSSE, type SseEvent } from './client'
import type {
  AuthResponse,
  User,
  UserSummary,
  SubjectListResponse,
  Subject,
  CreateSubjectRequest,
  UpdateSubjectRequest,
  // --- v4: space list / discovery (ORCHESTRATOR C4) ---
  MySpacesQuery,
  DiscoverQuery,
  PublicSubjectListResponse,
  DocumentInfo,
  DocumentListResponse,
  DocumentUploadResponse,
  IngestionStatus,
  Folder,
  FolderListResponse,
  ChatRequest,
  PageChatRequest,
  // --- v5: chat scope (ORCHESTRATOR C4/C5) ---
  ChatScope,
  ConversationDetail,
  ConversationInfo,
  ConversationSummary,
  StudyOverviewResponse,
  StudyGuideListResponse,
  StudyGuideDetail,
  CreateGuideRequest,
  QuizListResponse,
  QuizDetail,
  QuizSummary,
  CreateQuizRequest,
  QuizAttemptStart,
  QuizAttemptResult,
  AnswerSubmission,
  DeckListResponse,
  DeckDetail,
  DeckSummary,
  CreateDeckRequest,
  Flashcard,
  ReviewNextResponse,
  ReviewGradeValue,
  // --- v3 (S1): invites ---
  InviteInfo,
  InvitePreview,
  InviteAcceptResponse,
  // --- v3 (S2): profiles / attribution ---
  PublicProfile,
  ActivityEventInfo,
  // --- v4: multi-provider AI ---
  AiProvider,
} from '@/types'

export const authApi = {
  /** Register a new account. Returns an access token (auto-login). */
  async register(data: {
    email: string
    password: string
    full_name?: string
    /** URL handle (optional server-side; the register form requires it). */
    username?: string
  }): Promise<AuthResponse> {
    return api.post<AuthResponse>('/auth/register', data)
  },
  /**
   * Log in via the OAuth2 password flow. The token endpoint expects an
   * x-www-form-urlencoded body with `username`/`password` (NOT JSON).
   */
  async login(email: string, password: string): Promise<AuthResponse> {
    return api.postUrlEncoded<AuthResponse>('/auth/token', {
      username: email,
      password,
    })
  },
  /**
   * Begin a password reset. ALWAYS resolves 200 with a generic message whether
   * or not the email is registered (anti-enumeration) — the UI shows one success
   * state regardless.
   */
  async forgotPassword(email: string): Promise<{ message: string }> {
    return api.post<{ message: string }>('/auth/forgot-password', { email })
  },
  /**
   * Complete a password reset with the token from the emailed link. Resolves 200
   * on success; rejects with an ApiError on 400 (invalid/expired token) or 422
   * (password fails the 8..128 policy).
   */
  async resetPassword(token: string, newPassword: string): Promise<{ message: string }> {
    return api.post<{ message: string }>('/auth/reset-password', {
      token,
      new_password: newPassword,
    })
  },
  // --- Session 1: Google sign-in (CONTRACTS C2) ---------------------------
  /**
   * Exchange a Google Identity Services ID token (the `credential` from the
   * "Sign in with Google" button) for an app access token. Same AuthResponse
   * shape as password login, so callers reuse the same post-login path.
   * Rejects with an ApiError on 401 (invalid credential) or 503 (Google
   * sign-in not configured on the backend).
   */
  async google(credential: string): Promise<AuthResponse> {
    return api.post<AuthResponse>('/auth/google', { credential })
  },
}

// --- v4: multi-provider AI keys --------------------------------------------
// Hoisted so the deprecated Gemini-only wrappers below can delegate to the
// generic implementations without `usersApi` referencing itself in its own
// initializer.
/**
 * Store (or replace) the caller's API key for one provider. The server
 * validates the key against the live provider before saving, so a bad key
 * rejects with a 422 ApiError carrying a human-readable message — surface it
 * verbatim as the field/banner error.
 */
async function setAiKey(
  provider: AiProvider,
  apiKey: string,
): Promise<{ has_key: boolean }> {
  return api.put<{ has_key: boolean }>(`/users/me/ai-keys/${provider}`, {
    api_key: apiKey,
  })
}

/**
 * Reveal the caller's OWN key for a provider in plaintext (owner-only; the key
 * is stored with a reversible cipher — DECISIONS D5). The settings-page eye
 * toggle fetches lazily on each reveal and drops the plaintext on hide, so it
 * never lives in page state longer than needed. `api_key` is null when no key
 * is set (or a rotated server key made it undecryptable).
 */
async function getAiKey(provider: AiProvider): Promise<{ api_key: string | null }> {
  return api.get<{ api_key: string | null }>(`/users/me/ai-keys/${provider}`)
}

/** Delete the caller's stored key for a provider (204). */
async function removeAiKey(provider: AiProvider): Promise<void> {
  return api.delete<void>(`/users/me/ai-keys/${provider}`)
}

export const usersApi = {
  async me(): Promise<User> {
    return api.get<User>('/users/me')
  },
  async list(): Promise<UserSummary[]> {
    return api.get<UserSummary[]>('/users/')
  },
  /**
   * Set (or change) the caller's URL handle. Returns the updated profile.
   * Rejects with an ApiError on 409 (taken) or 422 (invalid/reserved) — the
   * caller maps those to a friendly field error.
   */
  async setUsername(username: string): Promise<User> {
    return api.put<User>('/users/me/username', { username })
  },
  /**
   * Live availability/validity check for a candidate handle (picker UI). Only a
   * convenience — the authoritative checks run on setUsername.
   */
  async usernameAvailable(u: string): Promise<{ available: boolean; valid: boolean }> {
    return api.get<{ available: boolean; valid: boolean }>(
      `/users/username-available?u=${encodeURIComponent(u)}`,
    )
  },
  // --- v4: multi-provider AI keys (see the hoisted helpers above) ----------
  setAiKey,
  getAiKey,
  removeAiKey,
  /**
   * Choose which provider runs AI steps by default when a request sends no
   * per-request override. Returns the updated profile (callers still refresh
   * via the auth store so every derived flag stays in sync).
   */
  async setAiProvider(provider: AiProvider): Promise<User> {
    return api.put<User>('/users/me/ai-provider', { provider })
  },

  // --- Legacy Gemini-only aliases (kept so nothing breaks mid-refactor) ----
  // The dedicated /users/me/gemini-key routes still exist server-side, but new
  // code should call the generic ai-keys endpoints above.
  /** @deprecated Use `setAiKey('gemini', …)`. */
  async setGeminiKey(apiKey: string): Promise<{ has_gemini_key: boolean }> {
    const res = await setAiKey('gemini', apiKey)
    return { has_gemini_key: res.has_key }
  },
  /** @deprecated Use `removeAiKey('gemini')`. */
  async removeGeminiKey(): Promise<void> {
    return removeAiKey('gemini')
  },
  /** @deprecated Use `getAiKey('gemini')`. */
  async getGeminiKey(): Promise<{ api_key: string | null }> {
    return getAiKey('gemini')
  },
  // --- v3 (S2): profiles / attribution (CONTRACTS C3) ---------------------
  /**
   * Update the caller's public-profile fields (bio, GitHub URL, full name).
   * Send only what changes; an explicit '' clears a field. The server
   * normalizes the GitHub value to `https://github.com/<handle>` and rejects a
   * non-github host / bad handle with a 422 the caller maps to a field error.
   */
  async updateProfile(data: {
    full_name?: string | null
    bio?: string | null
    github_url?: string | null
  }): Promise<User> {
    return api.patch<User>('/users/me', data)
  },
  /**
   * Fetch a user's PUBLIC profile by handle (case-insensitive) for the
   * `/u/:username` page. Rejects with a 404 ApiError for an unknown or reserved
   * handle. Never includes email/private data.
   */
  async getPublicProfile(username: string): Promise<PublicProfile> {
    return api.get<PublicProfile>(`/users/${encodeURIComponent(username)}`)
  },
}

/**
 * Serialize a params object into a `?a=1&b=2` suffix, skipping `undefined`,
 * `null` and empty strings so a bare `list()` sends NO query string at all and
 * behaves exactly like the pre-v4 call. Values are URL-encoded; booleans and
 * numbers stringify normally.
 */
function queryString(params: Record<string, string | number | boolean | undefined | null>): string {
  const sp = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null) continue
    const s = String(value)
    if (s === '') continue
    sp.set(key, s)
  }
  const qs = sp.toString()
  return qs ? `?${qs}` : ''
}

export const subjectsApi = {
  /**
   * Spaces the caller owns OR is a member of (ORCHESTRATOR C4). Optional
   * search/sort/visibility/relation params drive the Home page's filter bar;
   * omitted params fall back to the server defaults (`sort=recent`, all facets
   * `all`), so `list()` is identical to the legacy call.
   */
  async list(params: MySpacesQuery = {}): Promise<SubjectListResponse> {
    return api.get<SubjectListResponse>(`/subjects/${queryString({ ...params })}`)
  },
  /**
   * The public discovery catalogue (ORCHESTRATOR C4). Paginated: the response
   * carries the pre-limit `total` plus `has_more`. Server defaults are
   * `sort=newest`, `limit=30`, `offset=0`, `exclude_mine=true` — i.e. spaces the
   * caller already owns or joined are excluded unless you pass
   * `exclude_mine: false`.
   */
  async listPublic(params: DiscoverQuery = {}): Promise<PublicSubjectListResponse> {
    return api.get<PublicSubjectListResponse>(`/subjects/public${queryString({ ...params })}`)
  },
  /**
   * Update an owned subject (owner only). Supports the visibility toggle via
   * `is_global` plus optional name/description edits. Returns the updated Subject.
   */
  async update(subjectId: number, body: UpdateSubjectRequest): Promise<Subject> {
    return api.patch<Subject>(`/subjects/${subjectId}`, body)
  },
  /** Publish an owned subject to the community ("make public"). */
  async makePublic(subjectId: number): Promise<Subject> {
    return api.patch<Subject>(`/subjects/${subjectId}`, { is_global: true })
  },
  /** Unpublish an owned subject ("make private"). */
  async makePrivate(subjectId: number): Promise<Subject> {
    return api.patch<Subject>(`/subjects/${subjectId}`, { is_global: false })
  },
  /**
   * Delete an owned subject (owner or admin). Cascades its documents, folders and
   * conversations on the server. Returns 204.
   */
  async delete(subjectId: number): Promise<void> {
    return api.delete<void>(`/subjects/${subjectId}`)
  },
  /** Subscribe ("add to my knowledge"). Returns 204. */
  async subscribe(subjectId: number): Promise<void> {
    return api.post<void>(`/subjects/${subjectId}/subscribe`)
  },
  /** Unsubscribe ("remove from my knowledge"). Returns 204. */
  async unsubscribe(subjectId: number): Promise<void> {
    return api.delete<void>(`/subjects/${subjectId}/subscribe`)
  },
  async getBySlug(slug: string): Promise<Subject> {
    return api.get<Subject>(`/subjects/${slug}`)
  },
  async create(data: CreateSubjectRequest): Promise<Subject> {
    return api.post<Subject>('/subjects/', data)
  },
  async listMembers(subjectId: number): Promise<UserSummary[]> {
    return api.get<UserSummary[]>(`/subjects/${subjectId}/members`)
  },
  async addMember(subjectId: number, email: string): Promise<UserSummary> {
    return api.post<UserSummary>(`/subjects/${subjectId}/members`, { email })
  },
  async removeMember(subjectId: number, userId: number): Promise<void> {
    return api.delete<void>(`/subjects/${subjectId}/members/${userId}`)
  },
  // --- v3 (S2): profiles / attribution (CONTRACTS C3/C5) ------------------
  /**
   * Owner-scoped Space resolver for the Space page (Session 4). Resolves by
   * owner handle + slug. Rejects with a 403 ApiError ("This space is private")
   * for a private space the caller can't access, or 404 for an unknown
   * user/slug — so the Space page can distinguish the lock card from not-found.
   */
  async getByOwnerSlug(username: string, slug: string): Promise<Subject> {
    return api.get<Subject>(
      `/subjects/by-owner/${encodeURIComponent(username)}/${encodeURIComponent(slug)}`,
    )
  },
  /**
   * A space's activity feed (newest first). Owner or explicit member only — a
   * community browser of a public space gets a 403 ApiError. `limit` is 1..200.
   */
  async activity(subjectId: number, limit = 50): Promise<ActivityEventInfo[]> {
    return api.get<ActivityEventInfo[]>(
      `/subjects/${subjectId}/activity?limit=${limit}`,
    )
  },
  // NOTE (refactor v4, plan 08 §2): the `membersSummary` wrapper for
  // `GET /subjects/{id}/members/summary` was removed here. Every avatar stack
  // the UI renders is now fed by the embedded `Subject.members` (owner + up to
  // 5), which ships with the list responses at no extra round-trip. The backend
  // route is still live and covered by tests — re-add a typed wrapper when a
  // "see all members" affordance needs its fuller payload (11 members + total).
}

// --- v3 (S1): invites ------------------------------------------------------
// Invite-link API (CONTRACTS C2). Owner side: create/list/revoke a space's
// links; invitee side: preview (public — the client attaches the token when
// present, but the backend treats missing/invalid as guest, never 401) and
// accept. Session 2 adds its OWN region elsewhere — keep this block self-contained.
export const invitesApi = {
  /** Mint a new invite link for an owned space (owner only). 201 → InviteInfo. */
  async create(
    subjectId: number,
    body: { expires_in_days?: number | null; max_uses?: number | null } = {},
  ): Promise<InviteInfo> {
    return api.post<InviteInfo>(`/subjects/${subjectId}/invites`, body)
  },
  /** List a space's ACTIVE links, newest first (owner only). */
  async list(subjectId: number): Promise<InviteInfo[]> {
    return api.get<InviteInfo[]>(`/subjects/${subjectId}/invites`)
  },
  /** Revoke a link (owner only). Idempotent; 204. */
  async revoke(subjectId: number, inviteId: number): Promise<void> {
    return api.delete<void>(`/subjects/${subjectId}/invites/${inviteId}`)
  },
  /**
   * Public preview of a link by token (guests + authed). 404 for an unknown
   * token. `already_member` is false for guests / signed-in non-members.
   */
  async preview(token: string): Promise<InvitePreview> {
    return api.get<InvitePreview>(`/invites/${encodeURIComponent(token)}`)
  },
  /**
   * Accept an invite (auth required). Idempotent for owner/existing members
   * (`already_member: true`). Rejects with an ApiError on 404 (unknown) or 410
   * (revoked/expired/exhausted).
   */
  async accept(token: string): Promise<InviteAcceptResponse> {
    return api.post<InviteAcceptResponse>(`/invites/${encodeURIComponent(token)}/accept`)
  },
}

/**
 * Partially update a document (v5, ORCHESTRATOR C2). Both fields are optional
 * and the payload carries ONLY the keys actually present in `patch` — the server
 * distinguishes an absent `folder_id` ("leave it where it is") from an explicit
 * `null` ("move to the space root") via `model_fields_set`, so spreading a
 * fully-populated object and hoping `JSON.stringify` drops the `undefined`s
 * would silently break the "leave it" case.
 *
 * `folder_id` needs plain document access; `is_global` needs the DOCUMENT owner
 * or the SPACE owner (else 403) and rejects with a 400 in a private space
 * ("Visibility only applies in public spaces."). The two values read as
 * **Members only** (false) / **Visible to visitors** (true) — never "Private".
 *
 * Hoisted out of `documentsApi` so the thin `move` wrapper can delegate to it
 * without the object referencing itself in its own initializer (same reason as
 * the AI-key helpers above).
 */
async function updateDocument(
  documentId: number,
  patch: { folder_id?: number | null; is_global?: boolean },
): Promise<DocumentInfo> {
  const body: { folder_id?: number | null; is_global?: boolean } = {}
  if ('folder_id' in patch) body.folder_id = patch.folder_id
  if ('is_global' in patch) body.is_global = patch.is_global
  return api.patch<DocumentInfo>(`/documents/${documentId}`, body)
}

export const documentsApi = {
  async listBySubject(subjectId: number): Promise<DocumentListResponse> {
    return api.get<DocumentListResponse>(`/subjects/${subjectId}/documents`)
  },
  /**
   * Upload a document into a subject, optionally targeting a folder. Session 3
   * accepts PDF, Markdown (.md/.markdown), plain text (.txt) and images
   * (.png/.jpg/.jpeg/.webp) — the server maps the extension to a `file_type`.
   * `isGlobal` is only honored inside a PUBLIC space (forced false otherwise).
   * Ingestion is async: this resolves with a `pending` document (202).
   *
   * `provider` overrides which AI provider runs ingestion for this upload. The
   * request is multipart, so it travels as a form FIELD rather than JSON; omit
   * it (null) to use the account default.
   */
  async upload(
    subjectId: number,
    file: File,
    isGlobal = false,
    folderId: number | null = null,
    provider: AiProvider | null = null,
  ): Promise<DocumentUploadResponse> {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('is_global', String(isGlobal))
    if (folderId !== null) formData.append('folder_id', String(folderId))
    if (provider !== null) formData.append('provider', provider)
    return api.postForm<DocumentUploadResponse>(`/subjects/${subjectId}/documents`, formData)
  },
  /** Partial update: folder move and/or visibility (see `updateDocument` above). */
  update: updateDocument,
  /**
   * Move a document into another folder (or to the subject root when
   * folderId is null). Returns the updated document. Thin wrapper over
   * `update` — kept so existing call sites need no change.
   */
  async move(documentId: number, folderId: number | null): Promise<DocumentInfo> {
    return updateDocument(documentId, { folder_id: folderId })
  },
  async delete(documentId: number): Promise<void> {
    return api.delete<void>(`/documents/${documentId}`)
  },
  /**
   * Poll a document's ingestion progress. Callers poll every ~2s while the
   * status is `pending`/`processing` and stop on `completed`/`failed`.
   */
  async getStatus(documentId: number): Promise<IngestionStatus> {
    return api.get<IngestionStatus>(`/documents/${documentId}/status`)
  },
  /**
   * Re-run ingestion for a document (owner or admin only). Allowed only from a
   * terminal state; the document is reset to `pending` and re-enqueued (202).
   */
  async reingest(documentId: number): Promise<DocumentInfo> {
    return api.post<DocumentInfo>(`/documents/${documentId}/reingest`)
  },
  /**
   * Fetch the PDF file as an authenticated object URL. The caller must revoke
   * the returned URL when done (URL.revokeObjectURL).
   */
  async getFileObjectUrl(documentId: number): Promise<string> {
    return api.getObjectUrl(`/documents/${documentId}/file`)
  },
  /**
   * Fetch a single rendered page image as an authenticated object URL. The
   * caller must revoke the returned URL when done. PDF documents only (the
   * server returns 400 for other formats).
   *
   * `options.dpi` picks the render resolution (server window 96..400, default
   * 200 — anything outside is a 422). The viewer asks for a higher DPI once the
   * reader zooms past ~150% so the page stays crisp instead of turning to mush.
   * Omitting it keeps the request byte-identical to what it has always been.
   */
  async getPageImageObjectUrl(
    documentId: number,
    pageNumber: number,
    options?: { dpi?: number },
  ): Promise<string> {
    const query = options?.dpi !== undefined ? `?dpi=${encodeURIComponent(options.dpi)}` : ''
    return api.getObjectUrl(`/documents/${documentId}/pages/${pageNumber}/image${query}`)
  },
  /**
   * Fetch a document's raw file decoded as TEXT (with auth). Used by the viewer
   * to render markdown/plain-text documents (Session 3 multi-format viewer).
   */
  async getFileText(documentId: number): Promise<string> {
    return api.getText(`/documents/${documentId}/file`)
  },
}

export const foldersApi = {
  async listBySubject(subjectId: number): Promise<FolderListResponse> {
    return api.get<FolderListResponse>(`/subjects/${subjectId}/folders`)
  },
  async create(
    subjectId: number,
    name: string,
    parentId: number | null = null,
  ): Promise<Folder> {
    const body: { name: string; parent_id?: number | null } = { name }
    if (parentId !== null) body.parent_id = parentId
    return api.post<Folder>(`/subjects/${subjectId}/folders`, body)
  },
  async rename(folderId: number, name: string): Promise<Folder> {
    return api.patch<Folder>(`/folders/${folderId}`, { name })
  },
  /**
   * Reparent a folder (or move it to the subject root when parentId is null).
   * The backend rejects cyclic moves with a 400.
   */
  async reparent(folderId: number, parentId: number | null): Promise<Folder> {
    return api.patch<Folder>(`/folders/${folderId}`, { parent_id: parentId })
  },
  async delete(folderId: number): Promise<void> {
    return api.delete<void>(`/folders/${folderId}`)
  },
}

export const chatApi = {
  /**
   * Stream a chat message scoped to a subject, optionally narrowed to a folder
   * (request.folder_id). When folder_id is null/omitted the whole subject is
   * searched; when set, retrieval is limited to that folder + its subfolders.
   *
   * Returns an async generator of parsed SSE events. Protocol (see backend
   * `chat.py`): `meta` {conversation_id} → `delta` {text}* → `sources` [...] →
   * `done` {}; a mid-stream failure arrives as `error` {detail}. Pre-stream
   * failures (403/404/422) reject as an ApiError before any event is yielded.
   * Pass an AbortSignal to cancel generation.
   *
   * v5 (ORCHESTRATOR C4/C5) — an optional third argument narrows the turn. The
   * four UI scopes ride on two endpoints, and this is the ONLY place that
   * mapping lives:
   *
   * | scope.kind | endpoint      | body                                            |
   * |------------|---------------|-------------------------------------------------|
   * | `subject`  | POST /chat/   | message, subject_id, conversation_id?, provider? |
   * | `folder`   | POST /chat/   | + folder_id                                      |
   * | `document` | POST /chat/   | + document_id                                    |
   * | `page`     | POST /chat/page | message, document_id, page_number, …           |
   *
   * Omitting `scope` sends `request` through untouched, exactly as before v5.
   */
  streamMessage(
    request: ChatRequest,
    signal?: AbortSignal,
    scope?: ChatScope,
  ): AsyncGenerator<SseEvent> {
    // No scope -> byte-identical to the pre-v5 call. Callers that still pass
    // folder_id inside `request` keep working untouched.
    if (scope === undefined) return streamSSE('/chat/', request, signal)

    // 'page' is a DIFFERENT endpoint and a different agent (vision, not RAG), so
    // it cannot carry subject_id/folder_id — delegate to the page path.
    if (scope.kind === 'page') {
      if (scope.document_id === null || scope.page_number === null) {
        throw new Error("chatApi.streamMessage: 'page' scope needs document_id and page_number")
      }
      return chatApi.streamPageQuestion(
        {
          message: request.message,
          document_id: scope.document_id,
          page_number: scope.page_number,
          conversation_id: request.conversation_id ?? null,
          provider: request.provider ?? null,
        },
        signal,
      )
    }

    // Built key-by-key rather than spread: the backend 422s when BOTH folder_id
    // and document_id are present, so exactly one of them may ever be attached.
    const body: ChatRequest = {
      message: request.message,
      subject_id: request.subject_id,
      conversation_id: request.conversation_id ?? null,
      provider: request.provider ?? null,
    }
    if (scope.kind === 'folder') body.folder_id = scope.folder_id
    else if (scope.kind === 'document') body.document_id = scope.document_id
    return streamSSE('/chat/', body, signal)
  },
  /** Stream an "ask about this page" answer (same event protocol). */
  streamPageQuestion(
    request: PageChatRequest,
    signal?: AbortSignal,
  ): AsyncGenerator<SseEvent> {
    return streamSSE('/chat/page', request, signal)
  },
  async getConversation(conversationId: number): Promise<ConversationDetail> {
    return api.get<ConversationDetail>(`/chat/conversations/${conversationId}`)
  },
  async listConversations(subjectId: number): Promise<ConversationInfo[]> {
    return api.get<ConversationInfo[]>(`/chat/subjects/${subjectId}/conversations`)
  },
  // --- Session 4: global conversation list for the left sidebar (CONTRACTS C6) ---
  /**
   * The caller's conversations across ALL spaces, newest-activity-first. Each
   * row carries its space name + a derived `updated_at`, so the sidebar can
   * group by recency without extra requests.
   */
  async listAllConversations(): Promise<ConversationSummary[]> {
    return api.get<ConversationSummary[]>('/chat/conversations')
  },
  /** Rename a conversation (owner-only). Returns the updated conversation. */
  async renameConversation(conversationId: number, title: string): Promise<ConversationInfo> {
    return api.patch<ConversationInfo>(`/chat/conversations/${conversationId}`, { title })
  },
  /** Delete a conversation (owner-only, 204). */
  async deleteConversation(conversationId: number): Promise<void> {
    return api.delete<void>(`/chat/conversations/${conversationId}`)
  },
}

/**
 * Study tools API (guides, quizzes, flashcards). All artifacts are private to
 * the caller; generation runs in the background so create returns a `pending`
 * artifact — poll the corresponding `get` until `status === 'completed'`.
 * A missing/other-user artifact yields 404; a caller without an AI API key gets
 * 403 on the create endpoints (surface the friendly banner, same as chat). Each
 * create body accepts an optional `provider` override (see ProviderOverride).
 */
export const studyApi = {
  /**
   * All three Learn lists in one request — one auth + access check instead of
   * three, which is what makes the Learn tab paint promptly (v5 report #1).
   *
   * Callers MUST degrade gracefully: a deployment that predates this endpoint
   * answers 404/405, and `stores/study.ts` then falls back to the three list
   * calls below.
   */
  async overview(subjectId: number): Promise<StudyOverviewResponse> {
    return api.get<StudyOverviewResponse>(`/study/overview?subject_id=${subjectId}`)
  },

  // --- Guides ---
  async listGuides(subjectId: number): Promise<StudyGuideListResponse> {
    return api.get<StudyGuideListResponse>(`/study/guides?subject_id=${subjectId}`)
  },
  async createGuide(body: CreateGuideRequest): Promise<StudyGuideDetail> {
    return api.post<StudyGuideDetail>('/study/guides', body)
  },
  async getGuide(guideId: number): Promise<StudyGuideDetail> {
    return api.get<StudyGuideDetail>(`/study/guides/${guideId}`)
  },
  async deleteGuide(guideId: number): Promise<void> {
    return api.delete<void>(`/study/guides/${guideId}`)
  },

  // --- Quizzes ---
  async listQuizzes(subjectId: number): Promise<QuizListResponse> {
    return api.get<QuizListResponse>(`/study/quizzes?subject_id=${subjectId}`)
  },
  async createQuiz(body: CreateQuizRequest): Promise<QuizSummary> {
    return api.post<QuizSummary>('/study/quizzes', body)
  },
  async getQuiz(quizId: number): Promise<QuizDetail> {
    return api.get<QuizDetail>(`/study/quizzes/${quizId}`)
  },
  async deleteQuiz(quizId: number): Promise<void> {
    return api.delete<void>(`/study/quizzes/${quizId}`)
  },
  /** Start a new attempt; returns the attempt id + spoiler-free questions. */
  async startAttempt(quizId: number): Promise<QuizAttemptStart> {
    return api.post<QuizAttemptStart>(`/study/quizzes/${quizId}/attempts`)
  },
  /** Submit all answers; returns the score + per-question review (answer key). */
  async submitAttempt(
    quizId: number,
    attemptId: number,
    answers: AnswerSubmission[],
  ): Promise<QuizAttemptResult> {
    return api.post<QuizAttemptResult>(
      `/study/quizzes/${quizId}/attempts/${attemptId}/submit`,
      { answers },
    )
  },
  async getAttempt(quizId: number, attemptId: number): Promise<QuizAttemptResult> {
    return api.get<QuizAttemptResult>(
      `/study/quizzes/${quizId}/attempts/${attemptId}`,
    )
  },

  // --- Flashcard decks ---
  async listDecks(subjectId: number): Promise<DeckListResponse> {
    return api.get<DeckListResponse>(`/study/decks?subject_id=${subjectId}`)
  },
  async createDeck(body: CreateDeckRequest): Promise<DeckSummary> {
    return api.post<DeckSummary>('/study/decks', body)
  },
  async getDeck(deckId: number): Promise<DeckDetail> {
    return api.get<DeckDetail>(`/study/decks/${deckId}`)
  },
  async deleteDeck(deckId: number): Promise<void> {
    return api.delete<void>(`/study/decks/${deckId}`)
  },
  /** Fetch the next batch of due cards (`due_at <= now`), oldest-due first. */
  async reviewNext(deckId: number, limit = 20): Promise<ReviewNextResponse> {
    return api.get<ReviewNextResponse>(`/study/decks/${deckId}/review?limit=${limit}`)
  },
  /** Submit an SM-2 grade for a card (0/3/4/5); returns the rescheduled card. */
  async submitReview(
    deckId: number,
    cardId: number,
    grade: ReviewGradeValue,
  ): Promise<Flashcard> {
    return api.post<Flashcard>(`/study/decks/${deckId}/cards/${cardId}/review`, {
      grade,
    })
  },
  async addCard(
    deckId: number,
    front: string,
    back: string,
  ): Promise<Flashcard> {
    return api.post<Flashcard>(`/study/decks/${deckId}/cards`, { front, back })
  },
  async editCard(
    deckId: number,
    cardId: number,
    body: { front?: string; back?: string },
  ): Promise<Flashcard> {
    return api.patch<Flashcard>(`/study/decks/${deckId}/cards/${cardId}`, body)
  },
  async deleteCard(deckId: number, cardId: number): Promise<void> {
    return api.delete<void>(`/study/decks/${deckId}/cards/${cardId}`)
  },
}
