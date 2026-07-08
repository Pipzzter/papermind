import { describe, it, expect, beforeEach, vi } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import type { DocumentInfo, DocumentStatus } from '@/types'

// Mock the API layer the store depends on. Each test sets behaviour per-call.
vi.mock('@/api/services', () => ({
  subjectsApi: { list: vi.fn() },
  foldersApi: { listBySubject: vi.fn() },
  documentsApi: {
    listBySubject: vi.fn(),
    delete: vi.fn(),
    upload: vi.fn(),
    getStatus: vi.fn(),
    reingest: vi.fn(),
    move: vi.fn(),
  },
}))

import { documentsApi } from '@/api/services'
import { useMaterialsStore } from '../materials'

function makeDoc(id: number, overrides: Partial<DocumentInfo> = {}): DocumentInfo {
  return {
    id,
    subject_id: 1,
    filename: `doc-${id}.pdf`,
    total_pages: 3,
    uploaded_at: '2026-01-01T00:00:00Z',
    is_global: false,
    owner_id: 1,
    folder_id: null,
    file_type: 'pdf',
    status: 'completed' as DocumentStatus,
    page_count: 3,
    pages_processed: 3,
    error_message: null,
    ingested_at: '2026-01-01T00:01:00Z',
    ...overrides,
  }
}

/** Seed the store cache for subject 1 with the given documents. */
function seed(store: ReturnType<typeof useMaterialsStore>, docs: DocumentInfo[]) {
  // materialsFor returns a frozen placeholder until a real entry exists; trigger
  // creation by writing through the reactive cache the same way fetch does.
  store.cache.set(1, {
    folders: [],
    documents: docs,
    loading: false,
    loaded: true,
    error: '',
  })
}

describe('materials store — optimistic document delete', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('removes the document immediately and keeps it removed on success', async () => {
    const store = useMaterialsStore()
    seed(store, [makeDoc(1), makeDoc(2)])
    ;(documentsApi.delete as ReturnType<typeof vi.fn>).mockResolvedValue(undefined)

    await store.deleteDocument(1, 1)

    const docs = store.materialsFor(1).documents
    expect(docs.map((d) => d.id)).toEqual([2])
    expect(documentsApi.delete).toHaveBeenCalledWith(1)
  })

  it('reverts the removal (restoring order) when the API call fails', async () => {
    const store = useMaterialsStore()
    seed(store, [makeDoc(1), makeDoc(2), makeDoc(3)])
    ;(documentsApi.delete as ReturnType<typeof vi.fn>).mockRejectedValue(new Error('nope'))

    await expect(store.deleteDocument(1, 2)).rejects.toThrow('nope')

    // The middle document is restored at its original index.
    const docs = store.materialsFor(1).documents
    expect(docs.map((d) => d.id)).toEqual([1, 2, 3])
  })
})

describe('materials store — reingest optimism', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('reverts status back to failed when reingest fails', async () => {
    const store = useMaterialsStore()
    seed(store, [makeDoc(1, { status: 'failed', error_message: 'boom', ingested_at: null })])
    ;(documentsApi.reingest as ReturnType<typeof vi.fn>).mockRejectedValue(new Error('down'))

    await expect(store.reingestDocument(1, 1)).rejects.toThrow('down')

    const doc = store.materialsFor(1).documents[0]!
    expect(doc.status).toBe('failed')
    expect(doc.error_message).toBe('boom')
  })
})
