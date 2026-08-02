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

describe('ConversationSidebar — per-conversation scope chip (v5 · #10)', () => {
  const scoped = (scope: ConversationSummary['scope']): ConversationSummary => ({
    ...conv(9, new Date().toISOString()),
    scope,
  })

  it('shows the SERVER-built label, with no extra fetch', () => {
    seed([
      scoped({
        kind: 'page',
        folder_id: null,
        document_id: 11,
        page_number: 6,
        label: 'atlas.pdf · p.7',
      }),
    ])
    // The label arrives already 1-based from the server; the client re-derives
    // nothing, which is how this chip can never disagree with the composer's.
    expect(mountSidebar().get('[data-testid="conversation-scope-chip"]').text()).toContain(
      'atlas.pdf · p.7',
    )
  })

  it('labels a folder-scoped chat with the folder name', () => {
    seed([
      scoped({
        kind: 'folder',
        folder_id: 3,
        document_id: null,
        page_number: null,
        label: 'Week 1',
      }),
    ])
    expect(mountSidebar().get('[data-testid="conversation-scope-chip"]').text()).toContain(
      'Week 1',
    )
  })

  it('shows no chip for whole-space chats — including ones degraded by a delete', () => {
    // A conversation whose folder/document was deleted comes back as
    // kind:'subject' / "Whole space". Rendered as-is: no chip, exactly like a
    // chat that was never narrowed. No broken chip, and no special case.
    seed([
      scoped({
        kind: 'subject',
        folder_id: null,
        document_id: null,
        page_number: null,
        label: 'Whole space',
      }),
    ])
    expect(mountSidebar().find('[data-testid="conversation-scope-chip"]').exists()).toBe(false)
  })

  it('survives a payload with no scope field at all', () => {
    seed([conv(9, new Date().toISOString())])
    const wrapper = mountSidebar()
    expect(wrapper.find('[data-testid="conversation-scope-chip"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('Chat 9')
  })
})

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
