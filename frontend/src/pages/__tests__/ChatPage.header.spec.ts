import { describe, it, expect, beforeEach, beforeAll, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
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
import ChatPage from '../ChatPage.vue'

const noop = { template: '<div />' }
const router: Router = createRouter({
  history: createMemoryHistory(),
  routes: [
    { path: '/', component: noop },
    { path: '/library', component: noop },
    { path: '/chat', component: noop },
    { path: '/chat/:owner/:subjectSlug', component: noop },
    { path: '/study', component: noop },
    { path: '/space/:owner/:subjectSlug', component: noop },
    { path: '/:pathMatch(.*)*', component: noop },
  ],
})

// The chat page's 3-pane body + the header's ThemeToggle/UserMenu aren't under
// test here — stub them so the test focuses on "the global header (nav) replaced
// the bespoke bar, with a Space-linking breadcrumb".
const stubs = {
  ConversationSidebar: true,
  ChatPanel: true,
  MaterialsPanel: true,
  DocumentViewer: true,
  UploadModal: true,
  NewSubjectModal: true,
  ThemeToggle: true,
  UserMenu: true,
}

function makeSpace(): Subject {
  return {
    id: 1,
    name: 'Physics',
    slug: 'physics',
    description: null,
    created_at: '2026-01-01T00:00:00Z',
    document_count: 0,
    is_global: false,
    is_owner: true,
    member_count: 0,
    owner_username: 'ana',
  }
}

let pinia: Pinia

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

describe('ChatPage global header (PRODUCT §4.9 dead-end fix)', () => {
  it('renders the global nav links and a Space-linking breadcrumb', async () => {
    const wrapper = mount(ChatPage, { global: { plugins: [pinia, router], stubs } })
    await flushPromises()

    // Global nav is present (the bespoke bar had none of these) — the dead-end fix.
    const text = wrapper.text()
    expect(text).toContain('Library')
    expect(text).toContain('Study')

    // The breadcrumb Space name links to the canonical Space page (S4's route).
    const link = wrapper.find('a[href="/space/ana/physics"]')
    expect(link.exists()).toBe(true)
    expect(link.text()).toContain('Physics')

    wrapper.unmount()
  })
})
