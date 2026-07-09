import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { setActivePinia, createPinia, type Pinia } from 'pinia'
import { createRouter, createMemoryHistory, type Router } from 'vue-router'
import type { Subject } from '@/types'

// The stores load from the API; stub it so nothing hits the network.
vi.mock('@/api/services', () => ({
  subjectsApi: { list: vi.fn().mockResolvedValue({ subjects: [] }) },
  documentsApi: {},
  foldersApi: {},
  chatApi: { listAllConversations: vi.fn().mockResolvedValue([]) },
}))

import { subjectsApi, chatApi } from '@/api/services'
import { useAuthStore } from '@/stores/auth'
import { useMaterialsStore } from '@/stores/materials'
import { useQuickSwitcher } from '@/composables/useQuickSwitcher'
import QuickSwitcher from '../QuickSwitcher.vue'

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
    { path: '/profile', component: noop },
    { path: '/u/:username', component: noop },
    { path: '/:pathMatch(.*)*', component: noop },
  ],
})

function makeSpace(id: number, overrides: Partial<Subject> = {}): Subject {
  return {
    id,
    name: `Space ${id}`,
    slug: `space-${id}`,
    description: null,
    created_at: '2026-01-01T00:00:00Z',
    document_count: 0,
    is_global: false,
    is_owner: true,
    member_count: 0,
    owner_username: 'ana',
    ...overrides,
  }
}

let pinia: Pinia

beforeEach(async () => {
  pinia = createPinia()
  setActivePinia(pinia)
  vi.clearAllMocks()
  localStorage.clear()
  // vitest restoreMocks wipes the vi.mock factory defaults before each test —
  // re-arm the resolved values the stores await on open.
  ;(subjectsApi.list as ReturnType<typeof vi.fn>).mockResolvedValue({ subjects: [] })
  ;(chatApi.listAllConversations as ReturnType<typeof vi.fn>).mockResolvedValue([])
  // Reset the singleton open state between tests.
  useQuickSwitcher().close()
  await router.push('/')
  await router.isReady()
})

function seedAuthed() {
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
  const materials = useMaterialsStore()
  materials.subjects.push(makeSpace(1, { name: 'Physics', slug: 'physics' }))
}

function pressCtrlK() {
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, bubbles: true }))
}

function mountSwitcher() {
  return mount(QuickSwitcher, { global: { plugins: [pinia, router] } })
}

describe('QuickSwitcher (PRODUCT §4.15)', () => {
  it('opens on Ctrl+K and shows grouped results', async () => {
    seedAuthed()
    const wrapper = mountSwitcher()

    expect(wrapper.find('input[role="combobox"]').exists()).toBe(false)
    pressCtrlK()
    await flushPromises()

    expect(wrapper.find('input[role="combobox"]').exists()).toBe(true)
    expect(wrapper.find('[role="listbox"]').exists()).toBe(true)
    const text = wrapper.text()
    expect(text).toContain('Pages')
    expect(text).toContain('Spaces')
    expect(text).toContain('Physics')
    wrapper.unmount()
  })

  it('does NOT open for a signed-out user', async () => {
    // No auth seeded -> guest.
    const wrapper = mountSwitcher()
    pressCtrlK()
    await flushPromises()
    expect(wrapper.find('input[role="combobox"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('filters as you type and hides non-matching groups', async () => {
    seedAuthed()
    const wrapper = mountSwitcher()
    pressCtrlK()
    await flushPromises()

    await wrapper.find('input[role="combobox"]').setValue('physics')
    const options = wrapper.findAll('[role="option"]')
    expect(options).toHaveLength(1)
    expect(options[0]!.text()).toContain('Physics')
    // The page items are filtered out.
    expect(wrapper.text()).not.toContain('Library')
    wrapper.unmount()
  })

  it('navigates to the selected item on Enter', async () => {
    seedAuthed()
    const pushSpy = vi.spyOn(router, 'push')
    const wrapper = mountSwitcher()
    pressCtrlK()
    await flushPromises()

    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('physics')
    await input.trigger('keydown', { key: 'Enter' })

    expect(pushSpy).toHaveBeenCalledWith('/space/ana/physics')
    // The palette closes after navigating.
    expect(useQuickSwitcher().isOpen.value).toBe(false)
    wrapper.unmount()
  })
})
