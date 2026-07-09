import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { setActivePinia, createPinia, type Pinia } from 'pinia'
import type { ConversationSummary, Subject } from '@/types'

// Mock the API layer the stores load from (no network in tests).
vi.mock('@/api/services', () => ({
  subjectsApi: { list: vi.fn() },
  documentsApi: {},
  foldersApi: {},
  chatApi: { listAllConversations: vi.fn() },
}))

import { subjectsApi, chatApi } from '@/api/services'
import { useAuthStore } from '@/stores/auth'
import DashboardView from '../DashboardView.vue'

function makeSpace(id: number, overrides: Partial<Subject> = {}): Subject {
  return {
    id,
    name: `Space ${id}`,
    slug: `space-${id}`,
    description: null,
    created_at: '2026-01-01T00:00:00Z',
    document_count: 2,
    is_global: false,
    is_owner: true,
    member_count: 3,
    owner_username: 'ana',
    ...overrides,
  }
}

function makeConv(id: number, overrides: Partial<ConversationSummary> = {}): ConversationSummary {
  const ts = new Date().toISOString()
  return {
    id,
    subject_id: 1,
    subject_name: 'Linear Algebra',
    title: `Conversation ${id}`,
    created_at: ts,
    updated_at: ts,
    ...overrides,
  }
}

const stubs = {
  // Keep the card + modal shallow so the test targets DashboardView's own logic.
  LibrarySubjectCard: {
    props: ['subject', 'badge'],
    template: '<div class="space-card" :data-badge="badge">{{ subject.name }}</div>',
  },
  NewSubjectModal: true,
  RouterLink: { props: ['to'], template: '<a :href="to"><slot /></a>' },
}

let pinia: Pinia

beforeEach(() => {
  pinia = createPinia()
  setActivePinia(pinia)
  vi.clearAllMocks()
  localStorage.clear()
  // Signed-in user so the greeting + username-scoped bits render.
  const auth = useAuthStore()
  auth.token = 'header.payload.signature'
  auth.user = {
    id: 1,
    email: 'ana@example.com',
    full_name: 'Ana',
    username: 'ana',
    avatar_url: null,
    bio: null,
    github_url: null,
    has_gemini_key: true,
    is_admin: false,
  }
})

function mountDashboard() {
  return mount(DashboardView, { global: { plugins: [pinia], stubs } })
}

describe('DashboardView (PRODUCT §4.6)', () => {
  it('greets the user and renders recent conversations + spaces from the stores', async () => {
    ;(subjectsApi.list as ReturnType<typeof vi.fn>).mockResolvedValue({
      subjects: [
        makeSpace(1, { name: 'Linear Algebra', slug: 'linear-algebra' }),
        makeSpace(2, { name: 'Organic Chemistry', slug: 'organic-chemistry', is_global: true }),
      ],
    })
    ;(chatApi.listAllConversations as ReturnType<typeof vi.fn>).mockResolvedValue([
      makeConv(11, { title: 'Rank-nullity theorem', subject_id: 1, subject_name: 'Linear Algebra' }),
      makeConv(12, { title: 'Benzene rings', subject_id: 2, subject_name: 'Organic Chemistry' }),
    ])

    const wrapper = mountDashboard()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('Ana') // greeting includes the name
    expect(text).toContain('Recent conversations')
    expect(text).toContain('Rank-nullity theorem')
    expect(text).toContain('Benzene rings')

    // Your spaces reuses LibrarySubjectCard (stubbed) — one per space.
    const cards = wrapper.findAll('.space-card')
    expect(cards).toHaveLength(2)
    expect(cards[0]!.text()).toContain('Linear Algebra')

    // A recent-conversation row deep-links the exact conversation in chat.
    const links = wrapper.findAll('a').map((a) => a.attributes('href'))
    expect(links).toContain('/chat/ana/linear-algebra?c=11')
  })

  it('shows the new-user onboarding empty state when there are no spaces or chats', async () => {
    ;(subjectsApi.list as ReturnType<typeof vi.fn>).mockResolvedValue({ subjects: [] })
    ;(chatApi.listAllConversations as ReturnType<typeof vi.fn>).mockResolvedValue([])

    const wrapper = mountDashboard()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('Create your first space')
    expect(text).toContain('invite link')
    // No recent-conversations section in the empty state.
    expect(text).not.toContain('Recent conversations')
    expect(wrapper.findAll('.space-card')).toHaveLength(0)
  })

  it('toasts on a load failure instead of silently swallowing it', async () => {
    ;(subjectsApi.list as ReturnType<typeof vi.fn>).mockRejectedValue(new Error('boom'))
    ;(chatApi.listAllConversations as ReturnType<typeof vi.fn>).mockResolvedValue([])

    const { toastQueue } = await import('@/composables/useToast')
    const before = toastQueue.filter((t) => t.variant === 'error').length

    const wrapper = mountDashboard()
    await flushPromises()

    expect(toastQueue.filter((t) => t.variant === 'error').length).toBeGreaterThan(before)
    wrapper.unmount()
  })
})
