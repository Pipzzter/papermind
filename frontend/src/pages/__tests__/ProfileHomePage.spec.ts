import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises, RouterLinkStub, type VueWrapper } from '@vue/test-utils'
import { setActivePinia, createPinia, type Pinia } from 'pinia'
import type { ConversationSummary, Subject } from '@/types'

// No network: the page talks to subjectsApi directly and to chatApi via the
// chat store. Everything else in `services` is unused by this page.
vi.mock('@/api/services', () => ({
  authApi: {},
  usersApi: { me: vi.fn() },
  subjectsApi: { list: vi.fn() },
  documentsApi: {},
  foldersApi: {},
  chatApi: { listAllConversations: vi.fn() },
}))

import { subjectsApi, chatApi } from '@/api/services'
import { useAuthStore } from '@/stores/auth'
import ProfileHomePage from '../ProfileHomePage.vue'
import SpaceRow from '@/components/spaces/SpaceRow.vue'
import SpaceFilterBar from '@/components/spaces/SpaceFilterBar.vue'
import { defaultFilters } from '@/components/spaces/spaceFilters'

const listMock = vi.mocked(subjectsApi.list)
const convsMock = vi.mocked(chatApi.listAllConversations)

function makeSpace(id: number, overrides: Partial<Subject> = {}): Subject {
  return {
    id,
    name: `Space ${id}`,
    slug: `space-${id}`,
    description: `Description ${id}`,
    created_at: '2026-01-01T00:00:00Z',
    last_activity_at: '2026-07-30T00:00:00Z',
    joined_at: null,
    document_count: 2,
    is_global: false,
    is_owner: true,
    member_count: 3,
    owner_username: 'ana',
    owner: null,
    members: [],
    relation: 'owner',
    ...overrides,
  }
}

function makeConv(id: number, overrides: Partial<ConversationSummary> = {}): ConversationSummary {
  const ts = new Date().toISOString()
  return {
    id,
    subject_id: 1,
    subject_name: 'Space 1',
    title: `Conversation ${id}`,
    created_at: ts,
    updated_at: ts,
    ...overrides,
  }
}

let pinia: Pinia

beforeEach(() => {
  pinia = createPinia()
  setActivePinia(pinia)
  vi.clearAllMocks()
  localStorage.clear()

  listMock.mockResolvedValue({ subjects: [] })
  convsMock.mockResolvedValue([])

  const auth = useAuthStore()
  auth.token = 'header.payload.signature'
  auth.user = {
    id: 1,
    email: 'ana@example.com',
    full_name: 'Ana Lovelace',
    username: 'ana',
    avatar_url: null,
    bio: 'Studying compilers.',
    github_url: 'https://github.com/ana',
    has_gemini_key: true,
    has_openai_key: false,
    ai_provider: 'gemini',
    available_providers: ['gemini'],
    is_admin: false,
  }
})

function mountPage(): VueWrapper {
  return mount(ProfileHomePage, {
    global: {
      plugins: [pinia],
      stubs: { RouterLink: RouterLinkStub, NewSubjectModal: true },
    },
  })
}

describe('ProfileHomePage (plan 04)', () => {
  it('greets the user by first name and shows their handle', async () => {
    const w = mountPage()
    await flushPromises()

    // useGreeting picks the bucket from the local clock — assert the shape,
    // not the specific time of day the suite happens to run at.
    expect(w.find('h1').text()).toMatch(/^Good (morning|afternoon|evening|night), Ana$/)
    expect(w.text()).toContain('@ana')
    expect(w.text()).toContain('Studying compilers.')
  })

  it('renders one SpaceRow per space returned by the server', async () => {
    listMock.mockResolvedValue({
      subjects: [makeSpace(1, { name: 'Linear Algebra' }), makeSpace(2), makeSpace(3)],
    })

    const w = mountPage()
    await flushPromises()

    const rows = w.findAllComponents(SpaceRow)
    expect(rows).toHaveLength(3)
    expect(rows[0]!.props('space').name).toBe('Linear Algebra')
    expect(rows[0]!.props('variant')).toBe('mine')
    // The default fetch sends no params — the server default is `sort=recent`.
    expect(listMock).toHaveBeenCalledWith({})
  })

  it('gives each row Open / Chat / Learn actions', async () => {
    listMock.mockResolvedValue({ subjects: [makeSpace(1, { slug: 'algebra' })] })

    const w = mountPage()
    await flushPromises()

    const hrefs = w.findAllComponents(RouterLinkStub).map((l) => l.props('to'))
    expect(hrefs).toContain('/space/ana/algebra')
    expect(hrefs).toContain('/chat/ana/algebra')
    expect(hrefs).toContain('/space/ana/algebra?tab=learn')
  })

  it('re-queries with the new sort when the filter bar changes it', async () => {
    listMock.mockResolvedValue({ subjects: [makeSpace(1)] })

    const w = mountPage()
    await flushPromises()
    listMock.mockClear()

    w.findComponent(SpaceFilterBar).vm.$emit('update:modelValue', {
      ...defaultFilters('mine'),
      sort: 'name',
    })
    await flushPromises()

    expect(listMock).toHaveBeenCalledTimes(1)
    expect(listMock).toHaveBeenCalledWith({ sort: 'name' })
  })

  it('shows the onboarding empty state when the user has no spaces at all', async () => {
    const w = mountPage()
    await flushPromises()

    expect(w.text()).toContain('Create your first space')
    expect(w.findAllComponents(SpaceRow)).toHaveLength(0)
  })

  it('shows "No spaces match" (not onboarding) when filters exclude everything', async () => {
    listMock.mockResolvedValue({ subjects: [makeSpace(1)] })
    const w = mountPage()
    await flushPromises()

    listMock.mockResolvedValue({ subjects: [] })
    w.findComponent(SpaceFilterBar).vm.$emit('update:modelValue', {
      ...defaultFilters('mine'),
      q: 'nothing-matches',
    })
    await flushPromises()

    expect(w.text()).toContain('No spaces match')
    expect(w.text()).not.toContain('Create your first space')
    expect(listMock).toHaveBeenLastCalledWith({ q: 'nothing-matches' })
  })

  it('surfaces a load error with a retry that refetches', async () => {
    listMock.mockRejectedValueOnce(new Error('boom'))
    const w = mountPage()
    await flushPromises()

    expect(w.text()).toContain('boom')

    listMock.mockResolvedValue({ subjects: [makeSpace(7)] })
    await w.find('button.btn-outline').trigger('click')
    await flushPromises()

    expect(w.findAllComponents(SpaceRow)).toHaveLength(1)
  })

  it('lists the 5 most recent conversations, deep-linked into chat', async () => {
    listMock.mockResolvedValue({ subjects: [makeSpace(1, { slug: 'algebra' })] })
    convsMock.mockResolvedValue([
      makeConv(11, { title: 'Rank-nullity theorem', subject_id: 1 }),
      makeConv(12),
      makeConv(13),
      makeConv(14),
      makeConv(15),
      makeConv(16, { title: 'Sixth, dropped' }),
    ])

    const w = mountPage()
    await flushPromises()

    expect(w.text()).toContain('Recent conversations')
    expect(w.text()).toContain('Rank-nullity theorem')
    expect(w.text()).not.toContain('Sixth, dropped')

    const hrefs = w.findAllComponents(RouterLinkStub).map((l) => l.props('to'))
    expect(hrefs).toContain('/chat/ana/algebra?c=11')
  })

  it('hides the conversations section entirely when there are none', async () => {
    const w = mountPage()
    await flushPromises()
    expect(w.text()).not.toContain('Recent conversations')
  })

  it('renders a skeleton instead of crashing when the session user is missing', async () => {
    useAuthStore().user = null
    const w = mountPage()
    await flushPromises()

    expect(w.find('[aria-busy="true"]').exists()).toBe(true)
    expect(w.text()).not.toContain('@ana')
  })
})
