/**
 * Subjects & Documents & Chat API
 */

import { api } from './client'
import type {
  SubjectListResponse,
  Subject,
  DocumentListResponse,
  ChatRequest,
  ChatResponse,
  PageChatRequest,
  ConversationDetail,
  ConversationInfo,
} from '@/types'

const API_BASE = import.meta.env.VITE_API_URL || '/api/v1'

export const subjectsApi = {
  async list(): Promise<SubjectListResponse> {
    return api.get<SubjectListResponse>('/subjects/')
  },
  async getBySlug(slug: string): Promise<Subject> {
    return api.get<Subject>(`/subjects/${slug}`)
  },
  async create(data: { name: string; slug: string; semester: number; description?: string }): Promise<Subject> {
    return api.post<Subject>('/subjects/', data)
  },
}

export const documentsApi = {
  async listBySubject(subjectId: number): Promise<DocumentListResponse> {
    return api.get<DocumentListResponse>(`/subjects/${subjectId}/documents`)
  },
  async upload(subjectId: number, file: File) {
    const formData = new FormData()
    formData.append('file', file)
    return api.postForm(`/subjects/${subjectId}/documents`, formData)
  },
  async delete(documentId: number): Promise<void> {
    return api.delete(`/documents/${documentId}`)
  },
  getFileUrl(documentId: number): string {
    return `${API_BASE}/documents/${documentId}/file`
  },
  getPageImageUrl(documentId: number, pageNumber: number): string {
    return `${API_BASE}/documents/${documentId}/pages/${pageNumber}/image`
  },
}

export const chatApi = {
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

