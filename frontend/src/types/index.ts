export interface Subject {
  id: number
  name: string
  slug: string
  semester: number
  description: string | null
  created_at: string
  document_count: number
}

export interface SubjectListResponse {
  subjects: Subject[]
}

export interface DocumentInfo {
  id: number
  subject_id: number
  filename: string
  total_pages: number
  uploaded_at: string
}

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

