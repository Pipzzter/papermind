import { describe, it, expect } from 'vitest'
import { mount, RouterLinkStub } from '@vue/test-utils'
import DocumentRow from '../DocumentRow.vue'
import type { DocumentInfo, UserRef } from '@/types'

function docObj(over: Partial<DocumentInfo> = {}): DocumentInfo {
  return {
    id: 11,
    subject_id: 7,
    filename: 'notes.pdf',
    total_pages: 3,
    uploaded_at: new Date().toISOString(),
    is_global: false,
    owner_id: 1,
    uploaded_by: { id: 1, username: 'ana', full_name: 'Ana Ng', avatar_url: null } as UserRef,
    folder_id: null,
    file_type: 'pdf',
    status: 'completed',
    page_count: 3,
    pages_processed: 3,
    error_message: null,
    ingested_at: new Date().toISOString(),
    ...over,
  }
}

function mountRow(props: { doc: DocumentInfo; active?: boolean; canManage?: boolean }) {
  return mount(DocumentRow, {
    props,
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
}

describe('DocumentRow', () => {
  it('shows the uploader attribution chip, relative date and page count', () => {
    const w = mountRow({ doc: docObj() })
    // Uploader name from uploaded_by (attribution — DECISIONS D5).
    expect(w.text()).toContain('Ana Ng')
    // Recent upload → "just now".
    expect(w.text()).toContain('just now')
    // Page count.
    expect(w.text()).toContain('3 pages')
  })

  it('falls back to "Unknown" when the uploader was deleted', () => {
    const w = mountRow({ doc: docObj({ uploaded_by: null }) })
    expect(w.text()).toContain('Unknown')
  })

  it('emits select when a completed document is clicked', async () => {
    const w = mountRow({ doc: docObj() })
    const fileBtn = w.findAll('button').find((b) => b.text().includes('notes.pdf'))
    expect(fileBtn).toBeTruthy()
    await fileBtn!.trigger('click')
    expect(w.emitted('select')).toBeTruthy()
  })

  it('does not select a still-processing document', async () => {
    const w = mountRow({ doc: docObj({ status: 'processing' }) })
    const fileBtn = w.findAll('button').find((b) => b.text().includes('notes.pdf'))
    await fileBtn!.trigger('click')
    expect(w.emitted('select')).toBeFalsy()
  })

  it('shows move/delete actions only when canManage', () => {
    const managed = mountRow({ doc: docObj(), canManage: true })
    expect(managed.find('[aria-label="Move document to another folder"]').exists()).toBe(true)
    expect(managed.find('[aria-label="Delete document"]').exists()).toBe(true)

    const readonly = mountRow({ doc: docObj(), canManage: false })
    expect(readonly.find('[aria-label="Delete document"]').exists()).toBe(false)
  })
})
