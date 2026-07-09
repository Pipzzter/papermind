import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { setActivePinia, createPinia, type Pinia } from 'pinia'
import ConversationSidebar from '../ConversationSidebar.vue'
import { useChatStore } from '@/stores/chat'
import type { ConversationSummary } from '@/types'

// The store imports the API layer; stub it so nothing hits the network.
vi.mock('@/api/services', () => ({
  chatApi: {
    getConversation: vi.fn(),
    listConversations: vi.fn(),
    listAllConversations: vi.fn(),
    renameConversation: vi.fn(),
    deleteConversation: vi.fn(),
  },
}))

let pinia: Pinia

function seed(convs: ConversationSummary[]) {
  const store = useChatStore()
  store.conversations.push(...convs)
  return store
}

function conv(id: number, updated_at: string, subject_name = 'Physics'): ConversationSummary {
  return {
    id,
    subject_id: 100 + id,
    subject_name,
    title: `Chat ${id}`,
    created_at: updated_at,
    updated_at,
  }
}

beforeEach(() => {
  pinia = createPinia()
  setActivePinia(pinia)
  // Expanded by default (no persisted collapse).
  localStorage.clear()
})

function mountSidebar() {
  return mount(ConversationSidebar, { global: { plugins: [pinia] } })
}

describe('ConversationSidebar', () => {
  it('renders recency group headers and the space-name subtitle', () => {
    const today = new Date().toISOString()
    const old = new Date(2020, 0, 1).toISOString()
    seed([conv(1, today, 'Physics'), conv(2, old, 'History')])

    const wrapper = mountSidebar()
    const text = wrapper.text()
    expect(text).toContain('Today')
    expect(text).toContain('Older')
    expect(text).toContain('Physics')
    expect(text).toContain('History')
  })

  it('emits open with { subjectId, id } when a row is clicked', async () => {
    seed([conv(7, new Date().toISOString())])
    const wrapper = mountSidebar()

    await wrapper.get('button[aria-pressed]').trigger('click')

    const open = wrapper.emitted('open')
    expect(open).toHaveLength(1)
    expect(open![0][0]).toEqual({ subjectId: 107, id: 7 })
  })

  it('filters by the search query (title or space name)', async () => {
    seed([
      conv(1, new Date().toISOString(), 'Physics'),
      conv(2, new Date().toISOString(), 'Chemistry'),
    ])
    const wrapper = mountSidebar()

    await wrapper.get('input[type="search"]').setValue('chem')
    const text = wrapper.text()
    expect(text).toContain('Chemistry')
    expect(text).not.toContain('Physics')
  })

  it('shows the empty state when there are no conversations', () => {
    seed([])
    const wrapper = mountSidebar()
    expect(wrapper.text()).toContain('No chats yet.')
  })

  it('emits new-chat from the New chat button', async () => {
    seed([conv(1, new Date().toISOString())])
    const wrapper = mountSidebar()
    const newChat = wrapper.findAll('button').find((b) => b.text().includes('New chat'))
    await newChat!.trigger('click')
    expect(wrapper.emitted('new-chat')).toBeTruthy()
  })
})
