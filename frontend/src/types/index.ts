export interface User {
  id: number
  email: string
  full_name: string | null
  has_gemini_key: boolean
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
  document_count: number
  is_global: boolean
  is_owner: boolean
  member_count: number
  /**
   * Whether the current user has subscribed ("added to my knowledge") this
   * subject. Present on entries from GET /subjects/public; optional elsewhere.
   */
  is_subscribed?: boolean
}

export interface SubjectListResponse {
  subjects: Subject[]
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

export interface DocumentInfo {
  id: number
  subject_id: number
  filename: string
  total_pages: number
  uploaded_at: string
  is_global: boolean
  owner_id: number
  /** Parent folder id, or null when the document sits at the subject root. */
  folder_id: number | null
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

export interface ChatRequest {
  message: string
  subject_id: number
  /**
   * Optional folder to scope retrieval to. When null/omitted the whole subject
   * is used; when set, only that folder's materials (and subfolders) are
   * searched.
   */
  folder_id?: number | null
  conversation_id?: number | null
}

export interface PageChatRequest {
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

export interface ConversationInfo {
  id: number
  subject_id: number
  title: string | null
  created_at: string
}

export interface ConversationDetail {
  conversation: ConversationInfo
  messages: MessageInfo[]
}

