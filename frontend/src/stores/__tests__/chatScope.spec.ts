/**
 * Chat scope: store → chatApi → wire (v5 · report #10).
 *
 * These run against the REAL `chatApi` and stub only the transport (`streamSSE`),
 * because the thing worth locking down is the *request that leaves the browser*:
 * which URL, and which of `folder_id` / `document_id` is attached. Mocking
 * `chatApi` here would test nothing — the scope→endpoint mapping IS chatApi.
 *
 * The headline regression is the hijack: before v5 the composer picked its
 * endpoint from "is a document open in the viewer", so reading a document while
 * asking a space-wide question quietly POSTed to /chat/page.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import type { SseEvent } from '@/api/client'
import type { ChatScope, ConversationDetail } from '@/types'
import { WHOLE_SPACE_SCOPE } from '@/types'
import { documentScope, folderScope, pageScope } from '@/components/chat/chatScope'

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return { ...actual, streamSSE: vi.fn() }
})

import { streamSSE } from '@/api/client'
import { chatApi } from '@/api/services'
import { useChatStore } from '../chat'

const sse = streamSSE as unknown as ReturnType<typeof vi.fn>

async function* okStream(): AsyncGenerator<SseEvent> {
  yield { event: 'meta', data: { conversation_id: 42 } }
  yield { event: 'delta', data: { text: 'ok' } }
  yield { event: 'sources', data: [] }
  yield { event: 'done', data: {} }
}

/** The (url, body) the store actually sent. */
function sentRequest(): { url: string; body: Record<string, unknown> } {
  const call = sse.mock.calls[0]
  return { url: call[0] as string, body: call[1] as Record<string, unknown> }
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.clearAllMocks()
  localStorage.clear()
  sse.mockImplementation(() => okStream())
  // Background history refreshes fire in _runStream's finally — keep them off
  // the network without stubbing the streaming path we are testing.
  vi.spyOn(chatApi, 'listConversations').mockResolvedValue([])
  vi.spyOn(chatApi, 'listAllConversations').mockResolvedValue([])
})

describe('chat scope — what actually goes on the wire', () => {
  it('defaults to the whole space: POST /chat/ with neither folder_id nor document_id', async () => {
    const store = useChatStore()
    expect(store.scope).toEqual(WHOLE_SPACE_SCOPE)

    await store.sendMessage({ message: 'hi', subjectId: 7 })

    const { url, body } = sentRequest()
    expect(url).toBe('/chat/')
    expect(body.subject_id).toBe(7)
    expect(body.folder_id).toBeUndefined()
    expect(body.document_id).toBeUndefined()
  })

  it('folder scope sends folder_id (and never document_id)', async () => {
    const store = useChatStore()
    store.setScope(folderScope({ id: 3, name: 'Week 1' }))

    await store.sendMessage({ message: 'hi', subjectId: 7 })

    const { url, body } = sentRequest()
    expect(url).toBe('/chat/')
    expect(body.folder_id).toBe(3)
    expect(body.document_id).toBeUndefined()
  })

  it('document scope sends document_id (and never folder_id — both is a 422)', async () => {
    const store = useChatStore()
    store.setScope(documentScope({ id: 11, filename: 'atlas.pdf' }))

    await store.sendMessage({ message: 'hi', subjectId: 7 })

    const { url, body } = sentRequest()
    expect(url).toBe('/chat/')
    expect(body.document_id).toBe(11)
    expect(body.folder_id).toBeUndefined()
  })

  it('page scope goes to POST /chat/page with the RAW 0-based page number', async () => {
    const store = useChatStore()
    // The reader is looking at "page 7"; the wire value is the 0-based 6.
    store.setScope(pageScope({ id: 11, filename: 'atlas.pdf' }, 6))
    expect(store.scope.label).toBe('atlas.pdf · p.7')

    await store.sendMessage({ message: 'what is this?', subjectId: 7 })

    const { url, body } = sentRequest()
    expect(url).toBe('/chat/page')
    expect(body.document_id).toBe(11)
    expect(body.page_number).toBe(6)
    // The page endpoint is a different agent — it takes no space/folder.
    expect(body.subject_id).toBeUndefined()
    expect(body.folder_id).toBeUndefined()
  })

  it('REGRESSION: a document being open does not reroute a subject-scoped turn', async () => {
    // Pre-v5 this exact situation (viewer open, user asks a broad question)
    // POSTed to /chat/page. The store has no idea a viewer exists any more —
    // only `scope` decides, and it is still the default.
    const store = useChatStore()
    store.setScope({ ...WHOLE_SPACE_SCOPE })

    await store.sendMessage({ message: 'summarise the whole space', subjectId: 7 })

    expect(sentRequest().url).toBe('/chat/')
  })

  it('an explicit per-turn scope wins and becomes the chip', async () => {
    const store = useChatStore()
    const scope: ChatScope = documentScope({ id: 5, filename: 'notes.md' })

    await store.sendMessage({ message: 'hi', subjectId: 7, scope })

    expect(sentRequest().body.document_id).toBe(5)
    expect(store.scope.label).toBe('notes.md')
  })

  it('refuses a malformed page scope instead of silently widening it', async () => {
    const store = useChatStore()
    const broken: ChatScope = {
      kind: 'page',
      folder_id: null,
      document_id: null,
      page_number: null,
      label: 'broken',
    }

    await expect(store.sendMessage({ message: 'hi', subjectId: 7, scope: broken })).rejects.toThrow(
      /page/i,
    )
    expect(sse).not.toHaveBeenCalled()
    // …and the failed send left no armed controller behind to cancel the next one.
    expect(store.streaming).toBe(false)
  })
})

describe('chat scope — restoring it from a conversation', () => {
  function detail(scope?: ChatScope | null): ConversationDetail {
    return {
      conversation: {
        id: 1,
        subject_id: 7,
        title: 'c',
        created_at: '2026-01-01',
        ...(scope === undefined ? {} : { scope }),
      },
      messages: [],
    }
  }

  it('restores a persisted document scope into the chip', async () => {
    const store = useChatStore()
    vi.spyOn(chatApi, 'getConversation').mockResolvedValue(
      detail({
        kind: 'document',
        folder_id: null,
        document_id: 11,
        page_number: null,
        label: 'atlas.pdf',
      }),
    )

    await store.openConversation(7, 1)

    expect(store.scope.kind).toBe('document')
    expect(store.scope.document_id).toBe(11)
    expect(store.scope.label).toBe('atlas.pdf')
  })

  it('restores a persisted page scope with the server label already 1-based', async () => {
    const store = useChatStore()
    vi.spyOn(chatApi, 'getConversation').mockResolvedValue(
      detail({
        kind: 'page',
        folder_id: null,
        document_id: 11,
        page_number: 6,
        label: 'atlas.pdf · p.7',
      }),
    )

    await store.openConversation(7, 1)

    // Re-sendable verbatim: the wire value stays 0-based, the label stays 1-based.
    expect(store.scope.page_number).toBe(6)
    expect(store.scope.label).toBe('atlas.pdf · p.7')
  })

  it('falls back to WHOLE_SPACE_SCOPE when the payload has no scope at all', async () => {
    const store = useChatStore()
    store.setScope(folderScope({ id: 3, name: 'Week 1' }))
    vi.spyOn(chatApi, 'getConversation').mockResolvedValue(detail(undefined))

    await store.openConversation(7, 1)

    expect(store.scope).toEqual(WHOLE_SPACE_SCOPE)
  })

  it('renders a degraded scope as-is (deleted folder comes back as Whole space)', async () => {
    const store = useChatStore()
    vi.spyOn(chatApi, 'getConversation').mockResolvedValue(
      detail({
        kind: 'subject',
        folder_id: null,
        document_id: null,
        page_number: null,
        label: 'Whole space',
      }),
    )

    await store.openConversation(7, 1)

    expect(store.scope.kind).toBe('subject')
    expect(store.scope.label).toBe('Whole space')
  })

  it('a new chat widens back to the whole space', async () => {
    const store = useChatStore()
    store.setScope(documentScope({ id: 11, filename: 'atlas.pdf' }))
    store.newChat(7)
    expect(store.scope).toEqual(WHOLE_SPACE_SCOPE)
  })
})
