// ===========================================================================
// --- v4: multi-provider AI (Gemini + OpenAI) ---
// The app is bring-your-own-key. A user may store a Gemini key, an OpenAI key,
// or both, and pick which one runs each AI step (chat, page chat, study
// generation, ingestion). See usersApi.setAiKey / setAiProvider.
// ===========================================================================
/** An AI provider the user can bring their own API key for. */
export type AiProvider = 'gemini' | 'openai'

/**
 * Per-request provider override, accepted by every AI-backed request body
 * (chat, page chat, study guide/quiz/deck creation, document upload).
 * `null`/omitted means "use the account default" (`User.ai_provider`).
 */
export interface ProviderOverride {
  provider?: AiProvider | null
}

export interface User {
  id: number
  email: string
  full_name: string | null
  /**
   * URL handle used to scope space links (`/chat/<username>/<slug>`). Null until
   * the user picks one — Google/legacy users are gated to a "choose username"
   * page (the router redirects on a null value). See backend UserProfile.username.
   */
  username: string | null
  /**
   * Profile picture URL. Set for Google-linked accounts (Google's picture);
   * null for password users, who render their initial via UserAvatar. Added in
   * the v2 pivot (Session 0) — see backend UserProfile.avatar_url.
   */
  avatar_url: string | null
  /** Short free-text profile blurb (v3 S2, ≤500 chars); null when unset. */
  bio: string | null
  /** Normalized GitHub profile URL `https://github.com/<handle>` (v3 S2); null when unset. */
  github_url: string | null
  has_gemini_key: boolean
  /** Whether an OpenAI API key is stored for this user (v4 multi-provider). */
  has_openai_key: boolean
  /**
   * The EFFECTIVE default provider used when a request sends no override. Null
   * when the user has no key at all yet.
   */
  ai_provider: AiProvider | null
  /**
   * Providers the user actually has a usable key for, e.g. `["openai","gemini"]`.
   * The UI only offers a choice when this has 2+ entries. Typed as `string[]`
   * (the server's list is open-ended); narrow with the auth store's
   * `availableProviders` computed.
   */
  available_providers: string[]
  /** Whether this user is an administrator (may publish globally, delete any subject). */
  is_admin: boolean
}

/** A lighter user shape returned by member/user-list endpoints (no key flag). */
export interface UserSummary {
  id: number
  email: string
  full_name: string | null
}

export interface AuthResponse {
  access_token: string
  token_type: string
}

export interface Subject {
  id: number
  name: string
  slug: string
  description: string | null
  created_at: string
  /**
   * v4 (ORCHESTRATOR C3) — when anything last happened in this space, derived
   * server-side as `max(created_at, last activity event, last document upload)`.
   * Drives the `recent` / `active` sorts and the "updated {relative}" line on
   * SpaceRow. Always present (falls back to `created_at` for an empty space).
   */
  last_activity_at: string
  /**
   * v4 (ORCHESTRATOR C3) — when the CALLER joined this space (their
   * `subject_members.created_at`). Null when the caller owns the space or is not
   * a member (e.g. a discovery row). Drives the `joined` sort + "Joined {when}".
   */
  joined_at: string | null
  document_count: number
  is_global: boolean
  is_owner: boolean
  member_count: number
  /**
   * The owner's URL handle, used to build owner-scoped space links
   * (`/chat/<owner_username>/<slug>`). Null when the space has no owner (owner
   * deleted) or the owner hasn't picked a handle. Slugs are unique per owner, so
   * resolution matches on BOTH owner_username and slug.
   */
  owner_username: string | null
  /**
   * Full owner reference (v3 S2, CONTRACTS C4) — the shared UserRef for owner
   * chips on library / space / profile cards. Present on list, public, resolver
   * and profile responses; null when the space is unowned. Kept alongside
   * `owner_username` (used for URL building).
   */
  owner?: UserRef | null
  /**
   * Whether the current user has subscribed ("added to my knowledge") this
   * subject. Present on entries from GET /subjects/public; optional elsewhere.
   */
  is_subscribed?: boolean
  /**
   * v4 (ORCHESTRATOR C3) — avatar-stack preview: the owner first, then up to 5
   * members. Always a list (possibly empty); never carries an email (D5).
   */
  members: UserRef[]
  /**
   * v4 (ORCHESTRATOR C3) — the caller's relationship to this space, derived
   * server-side. `'owner'` when they own it, `'member'` when they have a
   * membership row, `'none'` for a space they only discovered.
   */
  relation: 'owner' | 'member' | 'none'
}

export interface SubjectListResponse {
  subjects: Subject[]
}

// --- v4: space list / discovery query params (ORCHESTRATOR C4) -------------
/** Sort keys accepted by `GET /subjects/` (the caller's own spaces). */
export type MySpaceSort = 'recent' | 'joined' | 'name' | 'newest'
/** Sort keys accepted by `GET /subjects/public` (the discovery catalogue). */
export type DiscoverSort = 'newest' | 'active' | 'members' | 'documents' | 'name'

/**
 * Query params for `GET /subjects/` — spaces the caller owns OR is a member of.
 * Every field is optional; omitting all of them reproduces the legacy call
 * (`sort=recent`, all facets `all`).
 */
export interface MySpacesQuery {
  q?: string
  sort?: MySpaceSort
  visibility?: 'all' | 'public' | 'private'
  relation?: 'all' | 'owner' | 'member'
}

/**
 * Query params for `GET /subjects/public` — the Discover catalogue. Defaults
 * server-side: `sort=newest`, `limit=30`, `offset=0`, `exclude_mine=true`.
 */
export interface DiscoverQuery {
  q?: string
  sort?: DiscoverSort
  limit?: number
  offset?: number
  exclude_mine?: boolean
}

/**
 * `GET /subjects/public` response — paginated, so it carries the pre-limit
 * `total` and a `has_more` flag for the "Load more" control.
 */
export interface PublicSubjectListResponse {
  subjects: Subject[]
  total: number
  has_more: boolean
}

export interface CreateSubjectRequest {
  name: string
  slug: string
  description?: string
  is_global?: boolean
}

/**
 * Partial update for an owned subject (PATCH /subjects/{id}). Used primarily by
 * the Knowledge Library visibility toggle (`is_global`), with optional metadata
 * edits. All fields are optional; send only what changes.
 */
export interface UpdateSubjectRequest {
  is_global?: boolean
  name?: string
  description?: string
}

/**
 * Ingestion lifecycle of a document. Uploads return `pending` immediately (202);
 * a background worker moves it through `processing` to a terminal `completed` or
 * `failed`. Only `completed` documents are chattable / viewable targets.
 */
export type DocumentStatus = 'pending' | 'processing' | 'completed' | 'failed'

// --- Session 3: multi-format documents (DECISIONS D7 / CONTRACTS C5, C8) ---
/**
 * Source format of an uploaded document. Drives the ingestion strategy
 * (backend) and which family the viewer renders (frontend):
 * pdf → paged image viewer; image → <img>; markdown → rendered; text → <pre>.
 */
export type FileType = 'pdf' | 'markdown' | 'text' | 'image'

export interface DocumentInfo {
  id: number
  subject_id: number
  filename: string
  total_pages: number
  uploaded_at: string
  is_global: boolean
  owner_id: number
  /**
   * The uploader as a shared UserRef (v3 S2, CONTRACTS C4): `documents.owner_id`
   * IS the uploader. Null when the owner row was deleted -> render "Unknown".
   * Present on list + single-document responses.
   */
  uploaded_by?: UserRef | null
  /** Parent folder id, or null when the document sits at the subject root. */
  folder_id: number | null
  /** Source format (Session 3); defaults server-side to 'pdf' for legacy rows. */
  file_type: FileType
  // --- Ingestion status (Session 3 background pipeline; see INGESTION-API.md) ---
  /** Current ingestion state. */
  status: DocumentStatus
  /** Total pages the worker will process; null until it opens the PDF. */
  page_count: number | null
  /** Pages processed so far (drives the progress bar). */
  pages_processed: number
  /** Failure reason (or a partial-failure warning on `completed`); null otherwise. */
  error_message: string | null
  /** ISO timestamp set when ingestion completed; null until then. */
  ingested_at: string | null
}

/** Response from GET /documents/{id}/status while polling ingestion progress. */
export interface IngestionStatus {
  document_id: number
  filename: string
  status: DocumentStatus
  page_count: number | null
  pages_processed: number
  total_chunks: number
  error_message: string | null
  ingested_at: string | null
}

/** A folder used to organise a subject's materials into a nested tree. */
export interface Folder {
  id: number
  subject_id: number
  /** Parent folder id, or null when the folder is at the subject root. */
  parent_id: number | null
  name: string
  created_at: string
}

export interface FolderListResponse {
  folders: Folder[]
}

/**
 * Upload now returns 202 with the freshly-created document in `pending` state
 * (ingestion runs in the background). Same shape as a list/move DocumentInfo.
 */
export type DocumentUploadResponse = DocumentInfo

export interface DocumentListResponse {
  documents: DocumentInfo[]
}

export interface SourceReference {
  document_id: number
  filename: string
  page_number: number
  snippet: string
  chunk_id: number
}

export interface ChatRequest extends ProviderOverride {
  message: string
  subject_id: number
  /**
   * Optional folder to scope retrieval to. When null/omitted the whole subject
   * is used; when set, only that folder's materials (and subfolders) are
   * searched.
   */
  folder_id?: number | null
  /**
   * v5 (CONTRACTS C4) — optional single document to scope retrieval to. Mutually
   * exclusive with `folder_id`: sending both is a 422. Build the body with
   * `chatApi.streamMessage(request, signal, scope)` rather than by hand.
   */
  document_id?: number | null
  conversation_id?: number | null
}

export interface PageChatRequest extends ProviderOverride {
  message: string
  document_id: number
  page_number: number
  conversation_id?: number | null
}

export interface ChatResponse {
  message: string
  sources: SourceReference[]
  conversation_id: number
}

export interface MessageInfo {
  id: number
  role: 'user' | 'assistant'
  content: string
  sources?: SourceReference[] | null
  created_at: string
}

// --- v5: chat scope (CONTRACTS C4/C5) --------------------------------------
/**
 * What a chat turn is allowed to look at. Four UI scopes over two endpoints:
 * `subject`/`folder`/`document` all POST /chat/ (retrieval-augmented), while
 * `page` POSTs /chat/page (the vision agent). See chatApi.streamMessage.
 */
export type ChatScopeKind = 'subject' | 'folder' | 'document' | 'page'

export interface ChatScope {
  kind: ChatScopeKind
  folder_id: number | null
  document_id: number | null
  page_number: number | null
  /** Human label for the scope chip. Server-built on conversations; client-built on a fresh pick. */
  label: string
}

/** The default, and what every conversation degrades to when its target is gone. */
export const WHOLE_SPACE_SCOPE: ChatScope = Object.freeze({
  kind: 'subject',
  folder_id: null,
  document_id: null,
  page_number: null,
  label: 'Whole space',
})

export interface ConversationInfo {
  id: number
  subject_id: number
  title: string | null
  created_at: string
  /**
   * v5 — the scope the last turn used, persisted server-side so reopening a
   * conversation restores its chip. Optional on the TS side on purpose: a server
   * that predates the field (or a cached response) must not break rendering —
   * fall back to `WHOLE_SPACE_SCOPE`.
   */
  scope?: ChatScope | null
}

export interface ConversationDetail {
  conversation: ConversationInfo
  messages: MessageInfo[]
}

// --- Session 4: global conversation list (CONTRACTS C6 / C8) ----------------
/**
 * One row of the caller's cross-space conversation list, returned by
 * GET /chat/conversations and shown in the ChatGPT-style left sidebar.
 * `subject_name` provides the space-name subtitle; `updated_at` is derived
 * server-side from the latest message time (falling back to `created_at`) and
 * drives the recency grouping (Today / Previous 7 days / Older).
 */
export interface ConversationSummary {
  id: number
  subject_id: number
  subject_name: string
  title: string | null
  created_at: string
  updated_at: string
  /**
   * v5 — same persisted scope as ConversationInfo, so the sidebar can render a
   * scope chip without a second fetch. Optional/nullable defensively; fall back
   * to `WHOLE_SPACE_SCOPE`.
   */
  scope?: ChatScope | null
}

// ===========================================================================
// Study tools (guides, quizzes, flashcards) — see backend app/schemas/study.py
// ===========================================================================

/** Generation status shared by all study artifacts. */
export type StudyStatus = 'pending' | 'generating' | 'completed' | 'failed'

/**
 * Scope a study artifact is generated from: a subject, optionally narrowed to a
 * single document OR a folder (recursive). At most one of document_id/folder_id.
 */
export interface StudyScope {
  subject_id: number
  document_id?: number | null
  folder_id?: number | null
}

// --- Study guides ---
export interface StudyGuideSummary {
  id: number
  subject_id: number
  document_id: number | null
  folder_id: number | null
  title: string
  status: StudyStatus
  error_message: string | null
  created_at: string
  completed_at: string | null
}

export interface StudyGuideDetail extends StudyGuideSummary {
  content_md: string | null
}

export interface StudyGuideListResponse {
  guides: StudyGuideSummary[]
}

export interface CreateGuideRequest extends StudyScope, ProviderOverride {
  title?: string
}

// --- Quizzes ---
export type QuestionType = 'mcq' | 'short_answer'
export type QuestionMix = 'mcq' | 'short_answer' | 'mixed'

export interface QuizSummary {
  id: number
  subject_id: number
  document_id: number | null
  folder_id: number | null
  title: string
  status: StudyStatus
  error_message: string | null
  question_count: number
  created_at: string
  completed_at: string | null
}

export interface QuizListResponse {
  quizzes: QuizSummary[]
}

export interface CreateQuizRequest extends StudyScope, ProviderOverride {
  title?: string
  num_questions: number
  question_mix: QuestionMix
}

/** A question as shown while taking a quiz (no answer key). */
export interface QuizQuestionPublic {
  id: number
  position: number
  type: QuestionType
  question: string
  options: string[] | null
  source_document_id: number | null
  source_page: number | null
}

export interface QuizDetail extends QuizSummary {
  questions: QuizQuestionPublic[]
}

export interface QuizAttemptStart {
  attempt_id: number
  quiz_id: number
  started_at: string
  questions: QuizQuestionPublic[]
}

export interface AnswerSubmission {
  question_id: number
  answer: string
}

/** Per-question review returned after submitting (includes answer key). */
export interface QuizAnswerResult {
  question_id: number
  position: number
  type: QuestionType
  question: string
  options: string[] | null
  given_answer: string | null
  correct_answer: string
  is_correct: boolean
  explanation: string | null
  feedback: string | null
  source_document_id: number | null
  source_page: number | null
  source_filename: string | null
}

export interface QuizAttemptResult {
  attempt_id: number
  quiz_id: number
  score: number
  correct_count: number
  total: number
  started_at: string
  finished_at: string | null
  results: QuizAnswerResult[]
}

// --- Flashcards ---
export interface DeckSummary {
  id: number
  subject_id: number
  document_id: number | null
  folder_id: number | null
  name: string
  status: StudyStatus
  error_message: string | null
  card_count: number
  due_count: number
  created_at: string
  completed_at: string | null
}

export interface DeckListResponse {
  decks: DeckSummary[]
}

export interface CreateDeckRequest extends StudyScope, ProviderOverride {
  name?: string
  max_cards: number
}

// --- Combined overview ---
/**
 * `GET /study/overview` — the three Learn lists in one request, so opening a
 * Space pays for one auth + access check instead of three.
 *
 * The element schemas are byte-identical to the three list endpoints
 * (ORCHESTRATOR C6), which is what lets the store commit them into exactly the
 * same fields and fall back to `listGuides`/`listQuizzes`/`listDecks` on a
 * deployment that predates this endpoint.
 */
export interface StudyOverviewResponse {
  guides: StudyGuideSummary[]
  quizzes: QuizSummary[]
  decks: DeckSummary[]
}

export interface Flashcard {
  id: number
  front: string
  back: string
  source_document_id: number | null
  source_page: number | null
  source_filename: string | null
  ease_factor: number
  interval_days: number
  repetitions: number
  due_at: string | null
  last_reviewed_at: string | null
}

export interface DeckDetail extends DeckSummary {
  cards: Flashcard[]
}

export interface ReviewNextResponse {
  deck_id: number
  due_count: number
  cards: Flashcard[]
}

/** SM-2 grade: 0=Again, 3=Hard, 4=Good, 5=Easy. */
export type ReviewGradeValue = 0 | 3 | 4 | 5

// ===========================================================================
// --- v3 (S0): shared ---
// New shapes introduced by the v3 collaborative-platform work. Wave-1 sessions
// (invites/profiles/attribution) build against these; see CONTRACTS C3/C8.
// ===========================================================================
/**
 * The ONLY user shape allowed on shared / public surfaces (DECISIONS D5): it
 * deliberately carries **no email**. Mirrors the backend `UserRef`
 * (schemas/user.py, added Session 2). Consumed by UserChip, per-document
 * uploader chips, member avatar stacks, and activity-feed actors.
 */
export interface UserRef {
  id: number
  username: string | null
  full_name: string | null
  avatar_url: string | null
}

// ===========================================================================
// --- v3 (S1): invites ---
// Invite-link shapes (CONTRACTS C2/C8). Consumed by invitesApi (services.ts),
// InviteManagerModal (owner side) and JoinPage (invitee side). Session 2 adds
// its OWN separate region below/around this one — keep these boundaries clean.
// ===========================================================================
/** An invite link as shown to its owner — mirrors backend InviteResponse. */
export interface InviteInfo {
  id: number
  token: string
  /** Pre-built shareable link: `{FRONTEND_BASE_URL}/join/{token}`. */
  url: string
  created_at: string
  /** ISO expiry, or null when the link never expires. */
  expires_at: string | null
  /** Optional cap on accepts, or null for unlimited. */
  max_uses: number | null
  use_count: number
  revoked_at: string | null
  /** Computed: not revoked, not expired, uses remaining. */
  is_active: boolean
}

/**
 * Public preview shown on the join page (guests AND authed users). Reveals only
 * the space name, its owner and a member count — never any documents (D3).
 * `already_member` is always false for guests.
 */
export interface InvitePreview {
  subject_name: string
  owner: UserRef | null
  member_count: number
  valid: boolean
  reason: 'expired' | 'revoked' | 'exhausted' | null
  already_member: boolean
}

/** Result of accepting an invite — carries the parts to route to the Space. */
export interface InviteAcceptResponse {
  subject_id: number
  owner_username: string | null
  slug: string
  name: string
  already_member: boolean
}

// ===========================================================================
// --- v3 (S2): profiles / attribution ---
// Session 2 (profiles, attribution & activity feed). Session 1 adds a SEPARATE
// invites region alongside this one — keep the boundaries clean for merge.
// See CONTRACTS C3/C4/C5/C8. (UserRef lives in the S0 region above; the
// User.bio/github_url, Subject.owner and DocumentInfo.uploaded_by field
// additions are inline on their interfaces, tagged "v3 S2".)
// ===========================================================================

/** Honest profile counters (no vanity metrics) — part of PublicProfile. */
export interface ProfileStats {
  public_spaces: number
  shared_documents: number
}

/**
 * Public profile payload from GET /users/{username} (`/u/:username` page).
 * Never carries email/private data (DECISIONS D4/D5). `spaces` are the user's
 * OWNED public spaces (same shape as GET /subjects/public rows).
 */
export interface PublicProfile {
  username: string
  full_name: string | null
  avatar_url: string | null
  bio: string | null
  github_url: string | null
  created_at: string
  stats: ProfileStats
  spaces: Subject[]
}

/**
 * One row of a space's activity feed (GET /subjects/{id}/activity), newest
 * first. `event_type` is an open string (forward-compatible; unknown types
 * render generically). For member add/remove the affected user is in
 * `payload.user` (UserRef-shaped). See CONTRACTS C5 and utils/activity.ts.
 */
export interface ActivityEventInfo {
  id: number
  event_type: string
  actor: UserRef | null
  payload: Record<string, unknown>
  created_at: string
}

/**
 * Member avatar-stack data (GET /subjects/{id}/members/summary): `members`
 * lists the owner first then up to 11 members; `count` is the total people
 * with access so the UI can render "+N".
 *
 * No client wrapper calls this today — refactor v4 moved every avatar stack onto
 * the embedded `Subject.members`. The shape is kept as the mirror of a live,
 * tested backend route.
 */
export interface MemberSummary {
  count: number
  members: UserRef[]
}

