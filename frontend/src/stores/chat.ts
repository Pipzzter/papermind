/**
 * Chat store
 *
 * Owns the live chat state that used to live as local refs in ChatPage (and was
 * therefore wiped on every refresh / subject switch):
 * - the active conversation id + its message list,
 * - streaming state (+ the AbortController backing the cancel button),
 * - a per-subject cache of the user's conversations (for the history panel),
 * - the "needs Gemini key" flag surfaced on a 403 so the UI can show a banner,
 * - last-open conversation persistence per subject (localStorage) so a refresh
 *   restores the conversation you were in.
 *
 * Sending goes through the SSE streaming endpoints: a placeholder assistant
 * message is appended, then `delta` events grow its `content` in place and the
 * final `sources` event swaps in citations.
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { chatApi } from '@/api/services'
import { ApiError, type SseEvent } from '@/api/client'
import type {
  MessageInfo,
  SourceReference,
  ConversationInfo,
  ConversationSummary,
} from '@/types'

const LAST_CONV_PREFIX = 'papermind_last_conv_'

function lastConvKey(subjectId: number): string {
  return `${LAST_CONV_PREFIX}${subjectId}`
}

function readLastConv(subjectId: number): number | null {
  try {
    const raw = localStorage.getItem(lastConvKey(subjectId))
    if (!raw) return null
    const n = Number(raw)
    return Number.isFinite(n) ? n : null
  } catch {
    return null
  }
}

function writeLastConv(subjectId: number, conversationId: number | null): void {
  try {
    if (conversationId === null) localStorage.removeItem(lastConvKey(subjectId))
    else localStorage.setItem(lastConvKey(subjectId), String(conversationId))
  } catch {
    /* ignore storage failures */
  }
}

export const useChatStore = defineStore('chat', () => {
  const messages = ref<MessageInfo[]>([])
  const conversationId = ref<number | null>(null)
  /** True while an SSE generation is in flight. */
  const streaming = ref(false)
  /** True after the first delta of the current stream (hides the indicator). */
  const streamStarted = ref(false)
  /** Set when a send fails with 403 (missing Gemini key) so the UI can banner. */
  const needsKey = ref(false)

  /** Per-subject conversation lists for the history panel. */
  const conversationsBySubject = ref<Map<number, ConversationInfo[]>>(new Map())

  /**
   * Global, cross-space conversation list for the ChatGPT-style left sidebar
   * (Session 4 / CONTRACTS C6). Newest-activity-first as returned by the API.
   */
  const conversations = ref<ConversationSummary[]>([])

  // Monotonic id for local message keys — replaces collision-prone Date.now().
  let messageSeq = 0
  const nextMessageId = () => ++messageSeq

  // Monotonic token for openConversation so a slow earlier open can't clobber a
  // faster later one (latest-wins guard — fixes the rapid-switch audit bug).
  let openSeq = 0

  let abortController: AbortController | null = null

  const hasMessages = computed(() => messages.value.length > 0)

  function conversationsFor(subjectId: number): ConversationInfo[] {
    return conversationsBySubject.value.get(subjectId) ?? []
  }

  /** Reset the chat pane (e.g. on subject/folder switch or "New chat"). */
  function reset(): void {
    abort()
    messages.value = []
    conversationId.value = null
    streamStarted.value = false
    needsKey.value = false
  }

  /** Start a brand-new conversation for a subject (clears the pane). */
  function newChat(subjectId: number): void {
    reset()
    writeLastConv(subjectId, null)
  }

  /** Load (refresh) the conversation list for a subject's history panel.
   *  Errors propagate so callers can surface them (e.g. a toast) instead of the
   *  panel silently reading "No chats yet" on a transient failure. */
  async function loadConversations(subjectId: number): Promise<void> {
    const list = await chatApi.listConversations(subjectId)
    conversationsBySubject.value.set(subjectId, list)
  }

  /** Load (refresh) the GLOBAL cross-space conversation list for the sidebar.
   *  Errors propagate for the caller to toast. */
  async function loadAllConversations(): Promise<void> {
    conversations.value = await chatApi.listAllConversations()
  }

  /** Open an existing conversation: load its messages into the pane.
   *
   *  Latest-wins: rapid row switching can fire several loads at once; only the
   *  most recent one is allowed to write to the pane (an earlier, slower reply
   *  is discarded) so the visible messages always match the active row. */
  async function openConversation(subjectId: number, id: number): Promise<void> {
    abort()
    const seq = ++openSeq
    // Reflect the target immediately so the active-row highlight tracks the
    // click even before the messages arrive.
    conversationId.value = id
    const detail = await chatApi.getConversation(id)
    if (seq !== openSeq) return // a newer open superseded this one — drop it.
    messages.value = detail.messages.map((m) => ({
      ...m,
      id: nextMessageId(),
    }))
    conversationId.value = id
    needsKey.value = false
    streamStarted.value = false
    writeLastConv(subjectId, id)
  }

  /**
   * Restore the last-open conversation for a subject (from localStorage) on
   * mount. Silently starts fresh if it's gone (deleted) or inaccessible.
   */
  async function restoreLastConversation(subjectId: number): Promise<void> {
    const id = readLastConv(subjectId)
    if (id === null) {
      reset()
      return
    }
    try {
      await openConversation(subjectId, id)
    } catch {
      writeLastConv(subjectId, null)
      reset()
    }
  }

  /** Cancel any in-flight generation (wired to the composer's stop button). */
  function abort(): void {
    if (abortController) {
      abortController.abort()
      abortController = null
    }
    streaming.value = false
  }

  /**
   * Drive one streamed turn: append the user message + an empty assistant
   * placeholder, then consume the SSE generator, growing the assistant content
   * per `delta` and swapping in `sources` at the end. `onEvent` lets the caller
   * react (e.g. scroll, refresh history) as events arrive.
   */
  async function _runStream(
    stream: AsyncGenerator<SseEvent>,
    userContent: string,
    subjectId: number,
    onEvent?: (ev: SseEvent) => void,
  ): Promise<void> {
    needsKey.value = false
    messages.value.push({
      id: nextMessageId(),
      role: 'user',
      content: userContent,
      created_at: new Date().toISOString(),
    })

    const assistant: MessageInfo = {
      id: nextMessageId(),
      role: 'assistant',
      content: '',
      sources: null,
      created_at: new Date().toISOString(),
    }
    messages.value.push(assistant)

    streaming.value = true
    streamStarted.value = false

    try {
      for await (const ev of stream) {
        if (ev.event === 'meta') {
          const data = ev.data as { conversation_id: number }
          conversationId.value = data.conversation_id
          writeLastConv(subjectId, data.conversation_id)
        } else if (ev.event === 'delta') {
          streamStarted.value = true
          const data = ev.data as { text: string }
          assistant.content += data.text
        } else if (ev.event === 'sources') {
          assistant.sources = ev.data as SourceReference[]
        } else if (ev.event === 'error') {
          const data = ev.data as { detail?: string }
          assistant.content =
            assistant.content || `Error: ${data.detail ?? 'Generation failed'}`
        }
        onEvent?.(ev)
      }
    } catch (e) {
      // Aborts are expected (user pressed stop) — leave the partial answer.
      if (e instanceof DOMException && e.name === 'AbortError') {
        if (!assistant.content) messages.value.pop()
      } else if (e instanceof ApiError && e.status === 403) {
        // Missing Gemini key: drop the empty bubbles, raise the banner flag.
        needsKey.value = true
        messages.value.pop() // assistant placeholder
        messages.value.pop() // user message (re-shown via banner context)
        throw e
      } else {
        assistant.content =
          assistant.content || `Error: ${e instanceof Error ? e.message : 'Failed'}`
      }
    } finally {
      streaming.value = false
      streamStarted.value = false
      abortController = null
      // Refresh both lists so a newly-created conversation appears/titles in the
      // per-space history AND the global sidebar. These are background refreshes,
      // so their errors are swallowed (the turn itself already succeeded).
      loadConversations(subjectId).catch(() => {})
      loadAllConversations().catch(() => {})
    }
  }

  /**
   * Prepare a retry of the last turn after a failed/errored assistant reply:
   * remove the errored assistant bubble + the user message that produced it and
   * return that user message's text so the caller can re-send it (re-using the
   * active context). Returns null when there's nothing retryable.
   */
  function popFailedTurnForRetry(): string | null {
    const msgs = messages.value
    const last = msgs[msgs.length - 1]
    if (!last) return null
    // Only retry a failed assistant turn (empty or "Error:"-prefixed).
    if (last.role !== 'assistant') return null
    if (last.content && !last.content.startsWith('Error:')) return null
    msgs.pop() // drop the failed assistant bubble
    const user = msgs[msgs.length - 1]
    if (!user || user.role !== 'user') return null
    msgs.pop() // drop the user message (the caller re-sends it fresh)
    return user.content
  }

  /** Send a subject/folder-scoped message and stream the answer. */
  async function sendMessage(params: {
    message: string
    subjectId: number
    folderId: number | null
  }): Promise<void> {
    if (streaming.value) return
    abortController = new AbortController()
    const stream = chatApi.streamMessage(
      {
        message: params.message,
        subject_id: params.subjectId,
        folder_id: params.folderId,
        conversation_id: conversationId.value,
      },
      abortController.signal,
    )
    await _runStream(stream, params.message, params.subjectId)
  }

  /** Send an "ask about this page" question and stream the answer. */
  async function sendPageQuestion(params: {
    message: string
    subjectId: number
    documentId: number
    pageNumber: number
    displayContent: string
  }): Promise<void> {
    if (streaming.value) return
    abortController = new AbortController()
    const stream = chatApi.streamPageQuestion(
      {
        message: params.message,
        document_id: params.documentId,
        page_number: params.pageNumber,
        conversation_id: conversationId.value,
      },
      abortController.signal,
    )
    await _runStream(stream, params.displayContent, params.subjectId)
  }

  /** Rename a conversation and update BOTH the per-subject cache and the global
   *  sidebar list (+ any open title). */
  async function renameConversation(
    subjectId: number,
    id: number,
    title: string,
  ): Promise<void> {
    await chatApi.renameConversation(id, title)
    const list = conversationsBySubject.value.get(subjectId)
    const found = list?.find((c) => c.id === id)
    if (found) found.title = title
    const global = conversations.value.find((c) => c.id === id)
    if (global) global.title = title
  }

  /** Delete a conversation; remove it from BOTH lists; if it was open, clear
   *  the pane. */
  async function deleteConversation(subjectId: number, id: number): Promise<void> {
    await chatApi.deleteConversation(id)
    const list = conversationsBySubject.value.get(subjectId)
    if (list) {
      conversationsBySubject.value.set(
        subjectId,
        list.filter((c) => c.id !== id),
      )
    }
    conversations.value = conversations.value.filter((c) => c.id !== id)
    if (conversationId.value === id) {
      reset()
      writeLastConv(subjectId, null)
    }
  }

  return {
    messages,
    conversationId,
    streaming,
    streamStarted,
    needsKey,
    hasMessages,
    conversations,
    conversationsFor,
    reset,
    newChat,
    loadConversations,
    loadAllConversations,
    openConversation,
    restoreLastConversation,
    abort,
    sendMessage,
    sendPageQuestion,
    popFailedTurnForRetry,
    renameConversation,
    deleteConversation,
  }
})
