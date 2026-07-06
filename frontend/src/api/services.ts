/**
 * Auth, Users, Subjects, Documents & Chat API
 */

import { api } from './client'
import type {
  AuthResponse,
  User,
  UserSummary,
  SubjectListResponse,
  Subject,
  CreateSubjectRequest,
  UpdateSubjectRequest,
  DocumentInfo,
  DocumentListResponse,
  DocumentUploadResponse,
  Folder,
  FolderListResponse,
  ChatRequest,
  ChatResponse,
  PageChatRequest,
  ConversationDetail,
  ConversationInfo,
} from '@/types'

export const authApi = {
  /** Register a new account. Returns an access token (auto-login). */
  async register(data: {
    email: string
    password: string
    full_name?: string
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
}

export const usersApi = {
  async me(): Promise<User> {
    return api.get<User>('/users/me')
  },
  async list(): Promise<UserSummary[]> {
    return api.get<UserSummary[]>('/users/')
  },
  async setGeminiKey(apiKey: string): Promise<{ has_gemini_key: boolean }> {
    return api.put<{ has_gemini_key: boolean }>('/users/me/gemini-key', { api_key: apiKey })
  },
  async removeGeminiKey(): Promise<void> {
    return api.delete<void>('/users/me/gemini-key')
  },
}

export const subjectsApi = {
  async list(): Promise<SubjectListResponse> {
    return api.get<SubjectListResponse>('/subjects/')
  },
  /**
   * All global/public subjects. Entries include is_owner / is_subscribed /
   * member_count / document_count so the Library page can show the right action.
   */
  async listPublic(): Promise<SubjectListResponse> {
    return api.get<SubjectListResponse>('/subjects/public')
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
}

export const documentsApi = {
  async listBySubject(subjectId: number): Promise<DocumentListResponse> {
    return api.get<DocumentListResponse>(`/subjects/${subjectId}/documents`)
  },
  /**
   * Upload a PDF into a subject, optionally targeting a folder. Ingestion is
   * slow; callers should disable the UI / show progress while this resolves.
   */
  async upload(
    subjectId: number,
    file: File,
    isGlobal = false,
    folderId: number | null = null,
  ): Promise<DocumentUploadResponse> {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('is_global', String(isGlobal))
    if (folderId !== null) formData.append('folder_id', String(folderId))
    return api.postForm<DocumentUploadResponse>(`/subjects/${subjectId}/documents`, formData)
  },
  /**
   * Move a document into another folder (or to the subject root when
   * folderId is null). Returns the updated document.
   */
  async move(documentId: number, folderId: number | null): Promise<DocumentInfo> {
    return api.patch<DocumentInfo>(`/documents/${documentId}`, { folder_id: folderId })
  },
  async delete(documentId: number): Promise<void> {
    return api.delete<void>(`/documents/${documentId}`)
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
   * caller must revoke the returned URL when done.
   */
  async getPageImageObjectUrl(documentId: number, pageNumber: number): Promise<string> {
    return api.getObjectUrl(`/documents/${documentId}/pages/${pageNumber}/image`)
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
   * Send a chat message scoped to a subject, optionally narrowed to a folder
   * (request.folder_id). When folder_id is null/omitted the whole subject is
   * searched; when set, retrieval is limited to that folder + its subfolders.
   */
  async send(request: ChatRequest): Promise<ChatResponse> {
    return api.post<ChatResponse>('/chat/', request)
  },
  async sendPageQuestion(request: PageChatRequest): Promise<ChatResponse> {
    return api.post<ChatResponse>('/chat/page', request)
  },
  async getConversation(conversationId: number): Promise<ConversationDetail> {
    return api.get<ConversationDetail>(`/chat/conversations/${conversationId}`)
  },
  async listConversations(subjectId: number): Promise<ConversationInfo[]> {
    return api.get<ConversationInfo[]>(`/chat/subjects/${subjectId}/conversations`)
  },
}
