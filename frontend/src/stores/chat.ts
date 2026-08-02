/**
 * Chat store
 *
 * Owns the live chat state that used to live as local refs in ChatPage (and was
 * therefore wiped on every refresh / subject switch):
 * - the active conversation id + its message list,
 * - streaming state (+ the AbortController backing the cancel button),
 * - a per-subject cache of the user's conversations (for the history panel),
 * - the "needs an AI key" flag surfaced on a 403 so the UI can show a banner,
 * - the active `ChatScope` (v5 · #10) — what the next turn is allowed to look at,
 * - last-open conversation persistence per subject (localStorage) so a refresh
 *   restores the conversation you were in.
 *
 * Sending goes through the SSE streaming endpoints: a placeholder assistant
 * message is appended, then `delta` events grow its `content` in place and the
 * final `sources` event swaps in citations.
 *
 * SCOPE (v5 · ORCHESTRATOR C4/C5). There used to be two senders — `sendMessage`
 * for subject/folder chat and `sendPageQuestion` for the vision agent — and the
 * *composer* decided which one to call based on whether a document happened to
 * be open. That is exactly the hijack report #10 described, so both collapsed
 * into one `sendMessage(..., scope)`; `chatApi.streamMessage` owns the
 * scope→endpoint mapping. The scope itself lives here because it is per
 * conversation: the server persists it (last turn wins) and hands it back on
 * open, so re-entering a chat restores the chip you left it on.
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { chatApi } from '@/api/services'
import { ApiError, type SseEvent } from '@/api/client'
import {
  WHOLE_SPACE_SCOPE,
  type AiProvider,
  type ChatScope,
  type MessageInfo,
  type SourceReference,
  type ConversationInfo,
  type ConversationSummary,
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
  /** Set when a send fails with 403 (no AI key at all) so the UI can banner. */
  const needsKey = ref(false)

  /**
   * What the next turn may look at. Defaults to the whole space and is NEVER
   * null — an empty chip is the bug we are fixing. Restored from the server on
   * `openConversation`, reset by `reset()` / `newChat()`.
   */
  const scope = ref<ChatScope>({ ...WHOLE_SPACE_SCOPE })

  /** Replace the active scope (the composer's scope bar drives this). */
  function setScope(next: ChatScope): void {
    scope.value = next
  }

  /** Widen back to the whole space (the composer's "Clear", and every reset). */
  function resetScope(): void {
    scope.value = { ...WHOLE_SPACE_SCOPE }
  }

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
    resetScope()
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
    // Restore the scope this conversation was last used with (server-persisted,
    // server-labelled). `scope` is optional on the wire on purpose: an older
    // server, or a response cached before v5, must not blank the chip. A
    // conversation whose folder/document was deleted comes back already degraded
    // to kind 'subject' / "Whole space" — render it as-is, no special case here.
    scope.value = detail.conversation.scope ?? { ...WHOLE_SPACE_SCOPE }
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

    messages.value.push({
      id: nextMessageId(),
      role: 'assistant',
      content: '',
      sources: null,
      created_at: new Date().toISOString(),
    })

    // Mutate the assistant bubble through the array element, NOT through the
    // object literal we just pushed. `messages` is a deep ref: it stores the raw
    // object and hands back a reactive proxy on read. Writing to the raw object
    // updates the data but notifies nothing, so the UI would repaint only when
    // some *other* ref changed — which is exactly the "one token, then the whole
    // message at once" bug. Writing through this proxy notifies per delta.
    // Non-null: the push immediately above guarantees this element exists.
    const assistant = messages.value[messages.value.length - 1]!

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
        // No AI key at all: drop the empty bubbles, raise the banner flag.
        // (A 422 — "you asked for a provider you have no key for" — is NOT a
        // key-less account, so it falls through to the generic error path.)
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

  /**
   * Send one scoped message and stream the answer. THE single send path.
   *
   * `scope` defaults to whatever the composer's chip currently shows. It is the
   * only thing that decides which endpoint runs — `chatApi.streamMessage` maps
   * `subject`/`folder`/`document` onto `POST /chat/` (attaching at most one of
   * `folder_id`/`document_id`, because sending both is a 422) and `page` onto
   * `POST /chat/page`'s vision agent.
   *
   * `subjectId` is still required even for a `page` turn: the page endpoint does
   * not take one, but the store needs it to remember the last-open conversation
   * and to refresh the right history list afterwards.
   *
   * `provider` is the per-request override picked in the composer; null/omitted
   * lets the server use the account default. Asking for a provider the user has
   * no key for is a deliberate 422 (never a silent fallback), so it surfaces as
   * a normal error rather than the "add a key" banner.
   */
  async function sendMessage(params: {
    message: string
    subjectId: number
    scope?: ChatScope | null
    provider?: AiProvider | null
  }): Promise<void> {
    if (streaming.value) return
    const turnScope = params.scope ?? scope.value
    const controller = new AbortController()
    let stream: AsyncGenerator<SseEvent>
    try {
      // Throws synchronously for a malformed 'page' scope (missing document id
      // or page number). Build the stream BEFORE arming `abortController` so a
      // rejected send never leaves a stale controller behind to cancel the next.
      stream = chatApi.streamMessage(
        {
          message: params.message,
          subject_id: params.subjectId,
          conversation_id: conversationId.value,
          provider: params.provider ?? null,
        },
        controller.signal,
        turnScope,
      )
    } catch (e) {
      controller.abort()
      throw e
    }
    abortController = controller
    // Keep the chip in step with what was actually just sent (matters when a
    // caller passes an explicit scope, e.g. "Ask about this page").
    scope.value = turnScope
    await _runStream(stream, params.message, params.subjectId)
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
    scope,
    hasMessages,
    conversations,
    conversationsFor,
    setScope,
    resetScope,
    reset,
    newChat,
    loadConversations,
    loadAllConversations,
    openConversation,
    restoreLastConversation,
    abort,
    sendMessage,
    popFailedTurnForRetry,
    renameConversation,
    deleteConversation,
  }
})
