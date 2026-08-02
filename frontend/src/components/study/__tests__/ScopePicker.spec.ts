import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import ScopePicker from '../ScopePicker.vue'
import type { StudyScope } from '@/types'

const DOCS = [
  { id: 42, filename: 'week1.pdf', status: 'completed' },
  { id: 43, filename: 'draft.pdf', status: 'processing' },
]

const h = vi.hoisted(() => ({
  listFolders: vi.fn(),
  listDocuments: vi.fn(),
  materials: { folders: [], documents: [], loading: false, loaded: false, error: '' } as {
    folders: unknown[]
    documents: unknown[]
    loading: boolean
    loaded: boolean
    error: string
  },
}))

vi.mock('@/api/services', () => ({
  foldersApi: { listBySubject: h.listFolders },
  documentsApi: { listBySubject: h.listDocuments },
}))

// Read-only dependency: the picker prefers the workbench's already-loaded
// materials over re-fetching on every GenerateModal open.
vi.mock('@/stores/materials', () => ({
  useMaterialsStore: () => ({ materialsFor: () => h.materials }),
}))

function mountPicker(props: Record<string, unknown> = {}) {
  return mount(ScopePicker, {
    props: { subjectId: 7, scope: { subject_id: 7 } as StudyScope, ...props },
  })
}

/** Last `update:scope` payload emitted by the picker. */
function lastScope(w: ReturnType<typeof mountPicker>): StudyScope | undefined {
  const events = w.emitted('update:scope') as StudyScope[][] | undefined
  return events?.at(-1)?.[0]
}

beforeEach(() => {
  h.materials = { folders: [], documents: [], loading: false, loaded: false, error: '' }
  h.listFolders.mockReset().mockResolvedValue({ folders: [] })
  h.listDocuments.mockReset().mockResolvedValue({ documents: DOCS })
})

describe('ScopePicker', () => {
  it('offers whole space / folder / document — and no space picker', async () => {
    const w = mountPicker()
    await flushPromises()

    const options = w.findAll('button').map((b) => b.text())
    expect(options).toEqual(['Whole space', 'folder', 'document'])
  })

  it('defaults to the whole space when no material is open', async () => {
    const w = mountPicker()
    await flushPromises()
    expect(lastScope(w)).toEqual({ subject_id: 7 })
  })

  it('defaults to the open material when one is selected in the workbench', async () => {
    const w = mountPicker({ defaultDocumentId: 42 })
    await flushPromises()

    expect(lastScope(w)).toEqual({ subject_id: 7, document_id: 42 })
    const active = w.findAll('button').find((b) => b.text() === 'document')
    expect(active?.classes().join(' ')).toContain('bg-accent/10')
  })

  it('defaults to the open folder when no document is open', async () => {
    const w = mountPicker({ defaultFolderId: 5 })
    await flushPromises()

    expect(lastScope(w)).toEqual({ subject_id: 7, folder_id: 5 })
    const active = w.findAll('button').find((b) => b.text() === 'folder')
    expect(active?.classes().join(' ')).toContain('bg-accent/10')
  })

  it('prefers an open document over an open folder', async () => {
    const w = mountPicker({ defaultDocumentId: 42, defaultFolderId: 5 })
    await flushPromises()
    expect(lastScope(w)).toEqual({ subject_id: 7, document_id: 42 })
  })

  it('lets the user widen the seeded scope back to the whole space', async () => {
    const w = mountPicker({ defaultDocumentId: 42 })
    await flushPromises()

    await w
      .findAll('button')
      .find((b) => b.text() === 'Whole space')
      ?.trigger('click')
    await flushPromises()
    expect(lastScope(w)).toEqual({ subject_id: 7 })
  })

  it('only offers fully-processed documents', async () => {
    const w = mountPicker({ defaultDocumentId: 42 })
    await flushPromises()

    const optionTexts = w.findAll('option').map((o) => o.text())
    expect(optionTexts.some((t) => t.includes('week1.pdf'))).toBe(true)
    expect(optionTexts.some((t) => t.includes('draft.pdf'))).toBe(false)
  })
})

describe('ScopePicker — materials reuse', () => {
  it('issues no folder/document request when the materials store is populated', async () => {
    h.materials = {
      folders: [{ id: 1, name: 'Lectures', parent_id: null }],
      documents: DOCS,
      loading: false,
      loaded: true,
      error: '',
    }
    const w = mountPicker({ defaultDocumentId: 42 })
    await flushPromises()

    expect(h.listFolders).not.toHaveBeenCalled()
    expect(h.listDocuments).not.toHaveBeenCalled()

    // …and it renders from the cache, not an empty list.
    const optionTexts = w.findAll('option').map((o) => o.text())
    expect(optionTexts.some((t) => t.includes('week1.pdf'))).toBe(true)
  })

  it('still fetches when the materials cache is cold', async () => {
    const w = mountPicker()
    await flushPromises()

    expect(h.listFolders).toHaveBeenCalledWith(7)
    expect(h.listDocuments).toHaveBeenCalledWith(7)
    expect(w.text()).not.toContain('Could not load')
  })
})
