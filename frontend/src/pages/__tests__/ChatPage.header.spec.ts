import { describe, it, expect, beforeEach, beforeAll, afterEach, vi } from 'vitest'
import { mount, flushPromises, type VueWrapper } from '@vue/test-utils'
import { setActivePinia, createPinia, type Pinia } from 'pinia'
import { createRouter, createMemoryHistory, type Router } from 'vue-router'
import type { Subject } from '@/types'

// Stub the API layer the chat/materials stores load from.
vi.mock('@/api/services', () => ({
  subjectsApi: { list: vi.fn() },
  documentsApi: { listBySubject: vi.fn().mockResolvedValue({ documents: [] }) },
  foldersApi: { listBySubject: vi.fn().mockResolvedValue({ folders: [] }) },
  chatApi: {
    listAllConversations: vi.fn().mockResolvedValue([]),
    getConversation: vi.fn(),
    listConversations: vi.fn().mockResolvedValue([]),
  },
}))

import { subjectsApi, documentsApi, foldersApi, chatApi } from '@/api/services'
import { useAuthStore } from '@/stores/auth'
import { useHeaderContext } from '@/composables/useHeaderContext'
import ChatPage from '../ChatPage.vue'

const noop = { template: '<div />' }
const router: Router = createRouter({
  history: createMemoryHistory(),
  routes: [
    { path: '/', name: 'home', component: noop },
    { path: '/library', name: 'library', component: noop },
    { path: '/chat', name: 'chat', component: noop },
    { path: '/chat/:owner/:subjectSlug', name: 'chat-subject', component: noop },
    { path: '/space/:owner/:subjectSlug', name: 'space', component: noop },
    { path: '/:pathMatch(.*)*', name: 'not-found', component: noop },
  ],
})

// The chat page's 3-pane body isn't under test here — stub it so the test
// focuses on "the page adopted the shared shell and publishes a breadcrumb".
const stubs = {
  ConversationSidebar: true,
  ChatPanel: true,
  MaterialsPanel: true,
  DocumentViewer: true,
  UploadModal: true,
  NewSubjectModal: true,
}

function makeSpace(): Subject {
  return {
    id: 1,
    name: 'Physics',
    slug: 'physics',
    description: null,
    created_at: '2026-01-01T00:00:00Z',
    last_activity_at: '2026-01-01T00:00:00Z',
    joined_at: null,
    document_count: 0,
    is_global: false,
    is_owner: true,
    member_count: 0,
    owner_username: 'ana',
    members: [],
    relation: 'owner',
  }
}

let pinia: Pinia
const mounted: VueWrapper[] = []

function mountChat() {
  const wrapper = mount(ChatPage, { global: { plugins: [pinia, router], stubs } })
  mounted.push(wrapper)
  return wrapper
}

beforeAll(() => {
  // jsdom lacks matchMedia; a few shell composables probe it defensively.
  if (!window.matchMedia) {
    window.matchMedia = ((q: string) => ({
      matches: false,
      media: q,
      onchange: null,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    })) as unknown as typeof window.matchMedia
  }
})

beforeEach(async () => {
  pinia = createPinia()
  setActivePinia(pinia)
  vi.clearAllMocks()
  localStorage.clear()
  // The crumb trail is module-singleton state (C2) — reset it between tests.
  useHeaderContext().setCrumbs([])
  // vitest restoreMocks wipes the vi.mock factory defaults before each test —
  // re-arm every resolved value the chat/materials stores await during mount.
  ;(subjectsApi.list as ReturnType<typeof vi.fn>).mockResolvedValue({ subjects: [makeSpace()] })
  ;(documentsApi.listBySubject as ReturnType<typeof vi.fn>).mockResolvedValue({ documents: [] })
  ;(foldersApi.listBySubject as ReturnType<typeof vi.fn>).mockResolvedValue({ folders: [] })
  ;(chatApi.listAllConversations as ReturnType<typeof vi.fn>).mockResolvedValue([])
  ;(chatApi.listConversations as ReturnType<typeof vi.fn>).mockResolvedValue([])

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

  await router.push('/chat/ana/physics')
  await router.isReady()
})

afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount()
})

describe('ChatPage adopts the shared shell (refactor-v4 · 07 §1)', () => {
  it('mounts NO header of its own — DefaultLayout renders the only one', async () => {
    const wrapper = mountChat()
    await flushPromises()

    // The page used to mount `<AppHeader compact>`, which made /chat render a
    // second header once the layout started rendering one for every route.
    expect(wrapper.find('header').exists()).toBe(false)
    expect(wrapper.findAllComponents({ name: 'AppHeader' })).toHaveLength(0)
    // …and none of the nav the header owns leaks into the page body.
    expect(wrapper.text()).not.toContain('Discover')
  })

  it('fills the box the layout hands it instead of claiming the viewport', async () => {
    const wrapper = mountChat()
    await flushPromises()

    // `h-screen` would overflow by the header's height (--app-header-h).
    const root = wrapper.get('[data-testid="chat-page"]')
    expect(root.classes()).not.toContain('h-screen')
    expect(root.classes()).toContain('h-full')
  })

  it('publishes the Space breadcrumb through useHeaderContext (C2)', async () => {
    mountChat()
    await flushPromises()

    const { crumbs } = useHeaderContext()
    expect(crumbs.value.map((c) => c.label)).toEqual(['Physics'])
    expect(crumbs.value[0].to).toEqual({
      name: 'space',
      params: { owner: 'ana', subjectSlug: 'physics' },
    })
  })

  it('clears the breadcrumb when the deep link matches no Space', async () => {
    ;(subjectsApi.list as ReturnType<typeof vi.fn>).mockResolvedValue({ subjects: [] })
    const wrapper = mountChat()
    await flushPromises()

    expect(useHeaderContext().crumbs.value).toEqual([])
    // The "Space not found" notice still renders — inside the page body now.
    expect(wrapper.text()).toContain('That Space could not be found')
  })
})

describe('ChatPage reading pane (refactor-v4 · 07 §2)', () => {
  it('defaults the materials pane to 46% and advertises the real clamp', async () => {
    const wrapper = mountChat()
    await flushPromises()

    const divider = wrapper.get('[role="separator"]')
    expect(divider.attributes('aria-valuenow')).toBe('46')
    // These used to be hardcoded 40/80 and never matched the actual clamp.
    expect(divider.attributes('aria-valuemin')).toBe('25')
    expect(divider.attributes('aria-valuemax')).toBe('78')
  })

  it('honours a stored width over the new default', async () => {
    localStorage.setItem('papermind_chat_panel_width', '30')
    const wrapper = mountChat()
    await flushPromises()

    expect(wrapper.get('[role="separator"]').attributes('aria-valuenow')).toBe('30')
  })
})
