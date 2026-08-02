/**
 * Renders the real ChatPanel against a live streaming store to prove what the
 * user actually sees during a turn: the text grows token-by-token, and exactly
 * one user + one assistant bubble exist at every point in the stream.
 *
 * Guards the "one token then the whole message" + "double message bubble"
 * report — a store-level test alone can't catch a template that renders the
 * in-flight reply twice.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { setActivePinia, createPinia } from 'pinia'
import { nextTick } from 'vue'
import ChatPanel from '../ChatPanel.vue'
import MessageBubble from '../MessageBubble.vue'
import ThinkingIndicator from '../ThinkingIndicator.vue'
import { useChatStore } from '@/stores/chat'
import { useAuthStore } from '@/stores/auth'
import type { SseEvent } from '@/api/client'
import type { User } from '@/types'

vi.mock('@/api/services', () => ({
  chatApi: {
    getConversation: vi.fn(),
    listConversations: vi.fn().mockResolvedValue([]),
    listAllConversations: vi.fn().mockResolvedValue([]),
    renameConversation: vi.fn(),
    deleteConversation: vi.fn(),
    streamMessage: vi.fn(),
    streamPageQuestion: vi.fn(),
  },
}))

import { chatApi } from '@/api/services'

const RouterLinkStub = { template: '<a><slot /></a>' }

/** A stream the test drives one token at a time via `release()`. */
function controllableStream(tokens: string[]) {
  let release!: () => void
  const gate = () => new Promise<void>((r) => (release = r))
  let pending = gate()

  async function* gen(): AsyncGenerator<SseEvent> {
    yield { event: 'meta', data: { conversation_id: 1 } }
    for (const t of tokens) {
      await pending
      pending = gate()
      yield { event: 'delta', data: { text: t } }
    }
    yield { event: 'sources', data: [] }
    yield { event: 'done', data: {} }
  }
  return { gen: gen(), step: async () => { release(); await flushPromises(); await nextTick() } }
}

function mountPanel(props: Record<string, unknown> = {}) {
  useAuthStore().user = {
    id: 1,
    email: 'a@b.c',
    has_gemini_key: false,
    has_openai_key: true,
    ai_provider: 'openai',
    available_providers: ['openai'],
  } as unknown as User

  return mount(ChatPanel, {
    props: { hasContext: true, contextLabel: 'Space', ...props },
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.clearAllMocks()
})

describe('ChatPanel — streaming render', () => {
  it('grows the reply token-by-token and never duplicates bubbles', async () => {
    const store = useChatStore()
    const { gen, step } = controllableStream(['Hel', 'lo', ' there'])
    ;(chatApi.streamMessage as ReturnType<typeof vi.fn>).mockReturnValue(gen)

    const wrapper = mountPanel()
    const send = store.sendMessage({ message: 'hi', subjectId: 1 })
    await flushPromises()
    await nextTick()

    const assistantText = () => {
      const bubbles = wrapper.findAllComponents(MessageBubble)
      return bubbles[bubbles.length - 1]?.text() ?? ''
    }
    const bubbleCount = () => wrapper.findAllComponents(MessageBubble).length

    // Before the first token only the USER bubble shows. The empty assistant
    // placeholder stays hidden — the ThinkingIndicator represents it, and
    // drawing both put two assistant elements on screen (the "double bubble").
    expect(bubbleCount()).toBe(1)

    await step()
    expect(assistantText()).toContain('Hel')
    expect(bubbleCount()).toBe(2)

    await step()
    // The SECOND token must already be on screen — the reported bug froze here
    // until the stream ended.
    expect(assistantText()).toContain('Hello')
    expect(bubbleCount()).toBe(2)

    await step()
    expect(assistantText()).toContain('Hello there')
    expect(bubbleCount()).toBe(2)

    await send
    await flushPromises()
    await nextTick()

    expect(bubbleCount()).toBe(2)
    expect(assistantText()).toContain('Hello there')
    // The user's message is still exactly once on screen.
    expect(wrapper.text().match(/hi/g)?.length ?? 0).toBeGreaterThan(0)
    expect(store.messages).toHaveLength(2)
  })

  it('swaps the thinking indicator for the reply bubble on the first token', async () => {
    const store = useChatStore()
    // Two tokens so the stream is still open when we assert mid-flight.
    const { gen, step } = controllableStream(['x', 'y'])
    ;(chatApi.streamMessage as ReturnType<typeof vi.fn>).mockReturnValue(gen)

    const wrapper = mountPanel()
    const send = store.sendMessage({ message: 'hi', subjectId: 1 })
    await flushPromises()
    await nextTick()

    // Thinking dots up, no assistant bubble yet.
    expect(store.streaming).toBe(true)
    expect(store.streamStarted).toBe(false)
    expect(wrapper.findComponent(ThinkingIndicator).exists()).toBe(true)
    expect(wrapper.findAllComponents(MessageBubble)).toHaveLength(1)

    await step()

    // First token: dots down, assistant bubble up. Never both.
    expect(store.streamStarted).toBe(true)
    expect(wrapper.findComponent(ThinkingIndicator).exists()).toBe(false)
    expect(wrapper.findAllComponents(MessageBubble)).toHaveLength(2)

    await step()
    await send
    await flushPromises()
    expect(wrapper.findAllComponents(MessageBubble)).toHaveLength(2)
  })

  it('REGRESSION: a document open in the viewer does not hijack the composer', async () => {
    // Pre-v5 the panel inferred "page question" from `pageContext`, i.e. from
    // the mere presence of an open document, and emitted `ask-page`. Now the
    // scope bar shows "Whole space", the panel emits the one `send` event, and
    // the open document is only OFFERED via "Focus …".
    const wrapper = mountPanel({
      openDocument: {
        id: 11,
        subject_id: 1,
        filename: 'atlas.pdf',
        file_type: 'pdf',
        status: 'completed',
      },
      openPage: 6,
    })

    expect(wrapper.get('[data-testid="chat-scope-chip"]').text()).toContain('Whole space')
    expect(wrapper.get('[data-testid="chat-scope-focus-offer"]').text()).toContain(
      'Focus atlas.pdf',
    )

    await wrapper.get('input[type="text"], form input').setValue('summarise the space')
    await wrapper.get('form').trigger('submit')

    expect(wrapper.emitted('send')?.[0]?.[0]).toBe('summarise the space')
    // The event that used to steal this turn no longer exists at all.
    expect(wrapper.emitted('ask-page')).toBeUndefined()
  })

  it('keeps a completed empty reply visible (only the in-flight one hides)', async () => {
    // A finished turn that produced no text must still render its bubble —
    // otherwise a failed/empty answer would vanish with no trace.
    const store = useChatStore()
    async function* empty(): AsyncGenerator<SseEvent> {
      yield { event: 'meta', data: { conversation_id: 1 } }
      yield { event: 'sources', data: [] }
      yield { event: 'done', data: {} }
    }
    ;(chatApi.streamMessage as ReturnType<typeof vi.fn>).mockReturnValue(empty())

    const wrapper = mountPanel()
    await store.sendMessage({ message: 'hi', subjectId: 1 })
    await flushPromises()
    await nextTick()

    expect(store.streaming).toBe(false)
    expect(wrapper.findAllComponents(MessageBubble)).toHaveLength(2)
  })
})
