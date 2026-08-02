import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises, RouterLinkStub } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import SpacePage from '../SpacePage.vue'
import MaterialsTab from '@/components/space/MaterialsTab.vue'
import ConfirmModal from '@/components/ui/ConfirmModal.vue'
import { ApiError } from '@/api/client'
import { setCrumbs, useHeaderContext } from '@/composables/useHeaderContext'
import type { DocumentInfo, Subject } from '@/types'

// Shared, mutable mock state (hoisted above the vi.mock factories).
const h = vi.hoisted(() => ({
  owner: 'ana',
  slug: 'linear-algebra',
  query: {} as Record<string, string>,
  documents: [] as DocumentInfo[],
  getByOwnerSlug: vi.fn(),
  activity: vi.fn(),
  ensureMaterials: vi.fn(),
  ensurePolling: vi.fn(),
  unsubscribe: vi.fn(),
  updateDocument: vi.fn(),
  replace: vi.fn(),
  push: vi.fn(),
}))

vi.mock('@/api/services', () => ({
  subjectsApi: {
    getByOwnerSlug: h.getByOwnerSlug,
    activity: h.activity,
    subscribe: vi.fn(),
    unsubscribe: h.unsubscribe,
    delete: vi.fn(),
  },
  studyApi: {
    listGuides: vi.fn().mockResolvedValue({ guides: [] }),
    listQuizzes: vi.fn().mockResolvedValue({ quizzes: [] }),
    listDecks: vi.fn().mockResolvedValue({ decks: [] }),
  },
  foldersApi: { listBySubject: vi.fn().mockResolvedValue({ folders: [] }) },
  documentsApi: {
    listBySubject: vi.fn().mockResolvedValue({ documents: [] }),
    update: h.updateDocument,
  },
  usersApi: {},
}))

vi.mock('@/stores/materials', () => ({
  useMaterialsStore: () => ({
    materialsFor: () => ({
      folders: [],
      documents: h.documents,
      loading: false,
      loaded: true,
      error: '',
    }),
    ensureMaterials: h.ensureMaterials,
    ensurePolling: h.ensurePolling,
    stopPolling: vi.fn(),
    moveDocument: vi.fn(),
    deleteDocument: vi.fn(),
    reingestDocument: vi.fn(),
  }),
}))

vi.mock('@/composables/useToast', () => ({
  useToast: () => ({ success: vi.fn(), error: vi.fn() }),
}))

// Avoid pulling the heavy DocumentViewer chain (blob URLs, markdown) into jsdom.
// NB: this used to say "pdfjs" — nothing in src/ has imported `pdfjs-dist` for a
// long time (pages are rendered to PNG server-side); see the report's hand-off.
vi.mock('@/components/space/SpaceViewer.vue', () => ({
  default: { name: 'SpaceViewer', template: '<div data-testid="space-viewer-stub" />' },
}))

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRoute: () => ({ params: { owner: h.owner, subjectSlug: h.slug }, query: h.query }),
    useRouter: () => ({ push: h.push, replace: h.replace }),
  }
})

function subjectObj(over: Partial<Subject> = {}): Subject {
  return {
    id: 7,
    name: 'Linear Algebra',
    slug: 'linear-algebra',
    description: 'Vectors & matrices',
    created_at: '2026-03-01T00:00:00Z',
    last_activity_at: '2026-03-02T00:00:00Z',
    joined_at: null,
    document_count: 2,
    is_global: false,
    is_owner: true,
    member_count: 3,
    owner_username: 'ana',
    owner: { id: 1, username: 'ana', full_name: 'Ana Ng', avatar_url: null },
    is_subscribed: false,
    members: [{ id: 1, username: 'ana', full_name: 'Ana Ng', avatar_url: null }],
    relation: 'owner',
    ...over,
  }
}

function docObj(over: Partial<DocumentInfo> = {}): DocumentInfo {
  return {
    id: 42,
    filename: 'week1.pdf',
    subject_id: 7,
    folder_id: null,
    total_pages: 10,
    status: 'completed',
    uploaded_at: '2026-03-01T00:00:00Z',
    file_type: 'pdf',
    ...over,
  } as DocumentInfo
}

function mountPage() {
  return mount(SpacePage, {
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
}

beforeEach(() => {
  setActivePinia(createPinia())
  h.owner = 'ana'
  h.slug = 'linear-algebra'
  h.query = {}
  h.documents = []
  h.getByOwnerSlug.mockReset()
  h.activity.mockReset().mockResolvedValue([])
  h.ensureMaterials.mockReset().mockResolvedValue(undefined)
  h.ensurePolling.mockReset()
  h.unsubscribe.mockReset().mockResolvedValue(undefined)
  h.updateDocument.mockReset()
  h.replace.mockReset()
  h.push.mockReset()
  setCrumbs([])
})

describe('SpacePage resolution', () => {
  it('200 → renders the workbench (header + materials pane + the four tabs)', async () => {
    h.getByOwnerSlug.mockResolvedValue(subjectObj())
    const w = mountPage()
    await flushPromises()

    expect(h.getByOwnerSlug).toHaveBeenCalledWith('ana', 'linear-algebra')
    expect(w.text()).toContain('Linear Algebra')
    // Right-pane tab strip.
    expect(w.text()).toContain('Overview')
    expect(w.text()).toContain('Learn')
    expect(w.text()).toContain('Activity')
    expect(w.text()).toContain('About')
    // Left pane is always Materials.
    expect(w.findComponent(MaterialsTab).exists()).toBe(true)
    // Materials tree was requested for the resolved subject.
    expect(h.ensureMaterials).toHaveBeenCalledWith(7)
    // Not a lock/not-found card.
    expect(w.text()).not.toContain('This space is private')
    expect(w.text()).not.toContain('Space not found')
  })

  it('403 → renders the private lock card, not the workbench', async () => {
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

describe('SpacePage tabs', () => {
  it('defaults to Overview (no ?tab=)', async () => {
    h.getByOwnerSlug.mockResolvedValue(subjectObj())
    const w = mountPage()
    await flushPromises()

    const overview = w.findAll('[role="tab"]').find((b) => b.text().includes('Overview'))
    expect(overview?.attributes('aria-selected')).toBe('true')
    // Overview shows the description + stat tiles, not the Learn sub-tabs.
    expect(w.text()).toContain('Vectors & matrices')
    expect(w.text()).not.toContain('Flashcards')
  })

  it('?tab=learn deep-links straight into Learn (the /study redirect target)', async () => {
    h.query = { tab: 'learn' }
    h.getByOwnerSlug.mockResolvedValue(subjectObj())
    const w = mountPage()
    await flushPromises()

    const learn = w.findAll('[role="tab"]').find((b) => b.text() === 'Learn')
    expect(learn?.attributes('aria-selected')).toBe('true')
    // The three Learn sub-tabs are present.
    expect(w.text()).toContain('Guides')
    expect(w.text()).toContain('Quizzes')
    expect(w.text()).toContain('Flashcards')
  })

  it('switching tabs writes ?tab= via router.replace', async () => {
    h.getByOwnerSlug.mockResolvedValue(subjectObj())
    const w = mountPage()
    await flushPromises()

    const about = w.findAll('[role="tab"]').find((b) => b.text() === 'About')
    await about?.trigger('click')
    expect(h.replace).toHaveBeenCalledWith({ query: { tab: 'about' } })
  })
})

describe('SpacePage material selection', () => {
  it('selecting a material shows the viewer over the tab content', async () => {
    h.documents = [docObj()]
    h.getByOwnerSlug.mockResolvedValue(subjectObj())
    const w = mountPage()
    await flushPromises()

    expect(w.find('[data-testid="space-viewer-stub"]').exists()).toBe(false)
    w.findComponent(MaterialsTab).vm.$emit('select', h.documents[0])
    await flushPromises()

    expect(w.find('[data-testid="space-viewer-stub"]').exists()).toBe(true)
  })
})

/**
 * fixes-v5 #4 — the space name was published as a header crumb AND rendered as
 * the `<h1>` two rows below it. Pure duplication; the user asked for it gone.
 */
describe('SpacePage header crumbs', () => {
  it('publishes no crumbs at all', async () => {
    const { crumbs } = useHeaderContext()
    // Seed a sentinel: if SpacePage published anything, this would be replaced.
    setCrumbs([{ label: 'sentinel' }])
    h.getByOwnerSlug.mockResolvedValue(subjectObj())
    const w = mountPage()
    await flushPromises()

    expect(crumbs.value).toEqual([{ label: 'sentinel' }])
    // …while the name is still on the page, as the workbench's own heading.
    expect(w.get('h1').text()).toBe('Linear Algebra')
  })
})

/** fixes-v5 #7 — leave from inside the space, delete if you own it. */
describe('SpacePage leave / delete', () => {
  const memberSubject = (over: Partial<Subject> = {}) =>
    subjectObj({ is_owner: false, is_subscribed: true, relation: 'member', ...over })

  function leaveButton(w: ReturnType<typeof mountPage>) {
    return w.find('[data-testid="leave-space"]')
  }
  /**
   * Scoped to the dialog on purpose: the header's own trigger is also labelled
   * "Leave space", so a page-wide text search finds the trigger and re-opens the
   * dialog instead of confirming it.
   */
  function confirmButton(w: ReturnType<typeof mountPage>, label: string) {
    const dialog = w.findComponent(ConfirmModal)
    return dialog.findAll('button').find((b) => b.text() === label)
  }

  it('a member sees Leave and not Settings', async () => {
    h.getByOwnerSlug.mockResolvedValue(memberSubject())
    const w = mountPage()
    await flushPromises()

    expect(leaveButton(w).exists()).toBe(true)
    expect(w.find('[aria-label="Space settings"]').exists()).toBe(false)
  })

  it('an owner sees Settings and not Leave', async () => {
    h.getByOwnerSlug.mockResolvedValue(subjectObj({ is_owner: true }))
    const w = mountPage()
    await flushPromises()

    expect(w.find('[aria-label="Space settings"]').exists()).toBe(true)
    expect(leaveButton(w).exists()).toBe(false)
  })

  it('confirming Leave calls unsubscribe then routes home', async () => {
    h.getByOwnerSlug.mockResolvedValue(memberSubject())
    const w = mountPage()
    await flushPromises()

    await leaveButton(w).trigger('click')
    await flushPromises()
    expect(w.text()).toContain('Leave this space?')
    // Not a type-to-confirm dialog — leaving is reversible.
    expect(w.find('input[type="text"]').exists()).toBe(false)

    await confirmButton(w, 'Leave space')!.trigger('click')
    await flushPromises()

    expect(h.unsubscribe).toHaveBeenCalledWith(7)
    expect(h.push).toHaveBeenCalledWith('/')
  })

  it('the confirm body says the data stays behind (public space)', async () => {
    h.getByOwnerSlug.mockResolvedValue(memberSubject({ is_global: true }))
    const w = mountPage()
    await flushPromises()
    await leaveButton(w).trigger('click')
    await flushPromises()

    expect(w.text()).toContain(
      'Your uploaded materials, conversations and study sets stay in this space and remain visible to the owner.',
    )
    expect(w.text()).toContain('You can rejoin a public space at any time.')
  })

  it('the private-space variant warns you will need a new invite', async () => {
    h.getByOwnerSlug.mockResolvedValue(memberSubject({ is_global: false }))
    const w = mountPage()
    await flushPromises()
    await leaveButton(w).trigger('click')
    await flushPromises()

    expect(w.text()).toContain('stay in this space and remain visible to the owner')
    expect(w.text()).toContain('This space is private — you will need a new invite to come back.')
    expect(w.text()).not.toContain('You can rejoin a public space')
  })

  it('surfaces the server message when leaving is refused', async () => {
    h.getByOwnerSlug.mockResolvedValue(memberSubject())
    h.unsubscribe.mockRejectedValue(new ApiError('Owners cannot leave their own space', 400))
    const w = mountPage()
    await flushPromises()

    await leaveButton(w).trigger('click')
    await flushPromises()
    await confirmButton(w, 'Leave space')!.trigger('click')
    await flushPromises()

    expect(w.text()).toContain('Owners cannot leave their own space')
    expect(h.push).not.toHaveBeenCalled()
  })

  it('deleting a space spells out that it is irreversible and cascades', async () => {
    h.getByOwnerSlug.mockResolvedValue(subjectObj({ is_owner: true }))
    const w = mountPage()
    await flushPromises()

    await w.get('[aria-label="Space settings"]').trigger('click')
    await flushPromises()
    // The settings modal owns the danger-zone trigger; go straight at the event.
    w.findComponent({ name: 'SubjectSettingsModal' }).vm.$emit('request-delete')
    await flushPromises()

    expect(w.text()).toContain('Delete space?')
    expect(w.text()).toContain('permanently and irreversibly')
    expect(w.text()).toContain('guides, quizzes and flashcards')
    // Still type-to-confirm.
    expect(w.find('input[type="text"]').exists()).toBe(true)
  })
})

/** fixes-v5 #9 — flipping `is_global` after upload (ORCHESTRATOR C2). */
describe('SpacePage document visibility', () => {
  it('patches the document and keeps the row in sync', async () => {
    const doc = docObj({ is_global: false })
    h.documents = [doc]
    h.getByOwnerSlug.mockResolvedValue(subjectObj({ is_global: true }))
    h.updateDocument.mockResolvedValue({ ...doc, is_global: true })
    const w = mountPage()
    await flushPromises()

    w.findComponent(MaterialsTab).vm.$emit('toggle-visibility', doc)
    await flushPromises()

    expect(h.updateDocument).toHaveBeenCalledWith(42, { is_global: true })
    expect(doc.is_global).toBe(true)
  })

  it('reverts the optimistic flip when the server refuses', async () => {
    const doc = docObj({ is_global: false })
    h.documents = [doc]
    h.getByOwnerSlug.mockResolvedValue(subjectObj({ is_global: true }))
    h.updateDocument.mockRejectedValue(new ApiError('Forbidden', 403))
    const w = mountPage()
    await flushPromises()

    w.findComponent(MaterialsTab).vm.$emit('toggle-visibility', doc)
    await flushPromises()

    expect(doc.is_global).toBe(false)
  })
})
