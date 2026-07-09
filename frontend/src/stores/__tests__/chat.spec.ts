import { describe, it, expect, beforeEach, vi } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import type { ConversationDetail, MessageInfo } from '@/types'

// Mock the API layer the store depends on.
vi.mock('@/api/services', () => ({
  chatApi: {
    getConversation: vi.fn(),
    listConversations: vi.fn().mockResolvedValue([]),
    listAllConversations: vi.fn().mockResolvedValue([]),
    renameConversation: vi.fn(),
    deleteConversation: vi.fn(),
  },
}))

import { chatApi } from '@/api/services'
import { useChatStore } from '../chat'

function detail(convId: number, text: string): ConversationDetail {
  return {
    conversation: { id: convId, subject_id: 1, title: `c${convId}`, created_at: '2026-01-01' },
    messages: [
      { id: 0, role: 'user', content: `q for ${text}`, created_at: '2026-01-01' },
      { id: 0, role: 'assistant', content: text, created_at: '2026-01-01' },
    ] as MessageInfo[],
  }
}

describe('chat store — openConversation latest-wins guard', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('applies only the most recent open when a slower earlier one resolves late', async () => {
    const store = useChatStore()

    // conv 1 resolves LATE (slow); conv 2 resolves FIRST (fast). The user
    // "clicked" 1 then 2 — the visible messages must end up as 2's.
    let resolve1!: (d: ConversationDetail) => void
    let resolve2!: (d: ConversationDetail) => void
    ;(chatApi.getConversation as ReturnType<typeof vi.fn>).mockImplementation(
      (id: number) =>
        new Promise<ConversationDetail>((res) => {
          if (id === 1) resolve1 = res
          else resolve2 = res
        }),
    )

    const p1 = store.openConversation(5, 1)
    const p2 = store.openConversation(5, 2)

    // The later request resolves first…
    resolve2(detail(2, 'answer TWO'))
    await p2
    expect(store.conversationId).toBe(2)
    expect(store.messages.map((m) => m.content)).toEqual(['q for answer TWO', 'answer TWO'])

    // …then the earlier, slower request resolves — it must be DISCARDED.
    resolve1(detail(1, 'answer ONE'))
    await p1
    expect(store.conversationId).toBe(2)
    expect(store.messages.map((m) => m.content)).toEqual(['q for answer TWO', 'answer TWO'])
  })

  it('assigns fresh local ids to loaded messages', async () => {
    const store = useChatStore()
    ;(chatApi.getConversation as ReturnType<typeof vi.fn>).mockResolvedValue(
      detail(1, 'hi'),
    )
    await store.openConversation(5, 1)
    const ids = store.messages.map((m) => m.id)
    // Non-colliding, monotonic local ids (not the server's 0/0).
    expect(new Set(ids).size).toBe(ids.length)
  })
})

describe('chat store — popFailedTurnForRetry', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('drops the failed pair and returns the last user text', () => {
    const store = useChatStore()
    store.messages.push(
      { id: 1, role: 'user', content: 'explain X', created_at: '' },
      { id: 2, role: 'assistant', content: 'Error: boom', created_at: '' },
    )
    const text = store.popFailedTurnForRetry()
    expect(text).toBe('explain X')
    expect(store.messages).toHaveLength(0)
  })

  it('returns null (and leaves messages) for a healthy assistant turn', () => {
    const store = useChatStore()
    store.messages.push(
      { id: 1, role: 'user', content: 'explain X', created_at: '' },
      { id: 2, role: 'assistant', content: 'A good answer', created_at: '' },
    )
    expect(store.popFailedTurnForRetry()).toBeNull()
    expect(store.messages).toHaveLength(2)
  })
})
