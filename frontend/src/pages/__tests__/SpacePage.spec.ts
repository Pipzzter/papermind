import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises, RouterLinkStub } from '@vue/test-utils'
import SpacePage from '../SpacePage.vue'
import { ApiError } from '@/api/client'
import type { Subject } from '@/types'

// Shared, mutable mock state (hoisted above the vi.mock factories).
const h = vi.hoisted(() => ({
  owner: 'ana',
  slug: 'linear-algebra',
  getByOwnerSlug: vi.fn(),
  membersSummary: vi.fn(),
  ensureMaterials: vi.fn(),
  push: vi.fn(),
}))

vi.mock('@/api/services', () => ({
  subjectsApi: {
    getByOwnerSlug: h.getByOwnerSlug,
    membersSummary: h.membersSummary,
    subscribe: vi.fn(),
    delete: vi.fn(),
  },
}))

vi.mock('@/stores/materials', () => ({
  useMaterialsStore: () => ({
    materialsFor: () => ({ folders: [], documents: [], loading: false, loaded: true, error: '' }),
    ensureMaterials: h.ensureMaterials,
    stopPolling: vi.fn(),
    moveDocument: vi.fn(),
    deleteDocument: vi.fn(),
    reingestDocument: vi.fn(),
  }),
}))

vi.mock('@/composables/useToast', () => ({
  useToast: () => ({ success: vi.fn(), error: vi.fn() }),
}))

// Avoid pulling the heavy DocumentViewer / pdfjs chain into jsdom.
vi.mock('@/components/space/SpaceViewer.vue', () => ({
  default: { name: 'SpaceViewer', template: '<div data-testid="space-viewer-stub" />' },
}))

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRoute: () => ({ params: { owner: h.owner, subjectSlug: h.slug } }),
    useRouter: () => ({ push: h.push }),
  }
})

function subjectObj(over: Partial<Subject> = {}): Subject {
  return {
    id: 7,
    name: 'Linear Algebra',
    slug: 'linear-algebra',
    description: 'Vectors & matrices',
    created_at: '2026-03-01T00:00:00Z',
    document_count: 2,
    is_global: false,
    is_owner: true,
    member_count: 3,
    owner_username: 'ana',
    owner: { id: 1, username: 'ana', full_name: 'Ana Ng', avatar_url: null },
    is_subscribed: false,
    ...over,
  }
}

function mountPage() {
  return mount(SpacePage, {
    global: { stubs: { RouterLink: RouterLinkStub, SplitPane: false } },
  })
}

beforeEach(() => {
  h.owner = 'ana'
  h.slug = 'linear-algebra'
  h.getByOwnerSlug.mockReset()
  h.membersSummary.mockReset()
  h.ensureMaterials.mockReset().mockResolvedValue(undefined)
  h.push.mockReset()
  h.membersSummary.mockResolvedValue({ count: 3, members: [] })
})

describe('SpacePage resolution', () => {
  it('200 → renders the space layout (name + owner + tabs) and loads materials', async () => {
    h.getByOwnerSlug.mockResolvedValue(subjectObj())
    const w = mountPage()
    await flushPromises()

    expect(h.getByOwnerSlug).toHaveBeenCalledWith('ana', 'linear-algebra')
    expect(w.text()).toContain('Linear Algebra')
    // Tab strip present.
    expect(w.text()).toContain('Materials')
    expect(w.text()).toContain('Activity')
    expect(w.text()).toContain('About')
    // Materials tree was requested for the resolved subject.
    expect(h.ensureMaterials).toHaveBeenCalledWith(7)
    // Not a lock/not-found card.
    expect(w.text()).not.toContain('This space is private')
    expect(w.text()).not.toContain('Space not found')
  })

  it('403 → renders the private lock card, not the layout', async () => {
    h.getByOwnerSlug.mockRejectedValue(new ApiError('This space is private', 403))
    const w = mountPage()
    await flushPromises()

    expect(w.text()).toContain('This space is private')
    expect(w.text()).toContain('invite link')
    expect(h.ensureMaterials).not.toHaveBeenCalled()
  })

  it('404 → renders the not-found card', async () => {
    h.getByOwnerSlug.mockRejectedValue(new ApiError('Space not found', 404))
    const w = mountPage()
    await flushPromises()

    expect(w.text()).toContain('Space not found')
    expect(h.ensureMaterials).not.toHaveBeenCalled()
  })

  it('unexpected error → renders a retry card', async () => {
    h.getByOwnerSlug.mockRejectedValue(new ApiError('boom', 500))
    const w = mountPage()
    await flushPromises()

    expect(w.text()).toContain('Something went wrong')
    expect(w.text()).toContain('Try again')
  })
})
