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

function mountRow(props: {
  doc: DocumentInfo
  active?: boolean
  canManage?: boolean
  canToggleVisibility?: boolean
  retrying?: boolean
}) {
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
})

/**
 * fixes-v5 #3(a). The row used to make only line 1 clickable; line 2 (uploader,
 * date, page count — roughly half the row) was inert, so aiming at the middle of
 * a row did nothing and the user clicked again. These are the regression tests.
 */
describe('DocumentRow — the whole row is the click target', () => {
  it('emits select when the METADATA line is clicked, not just the filename', async () => {
    const w = mountRow({ doc: docObj() })
    // The second line — find it by the text only it carries.
    const meta = w.findAll('div').find((d) => d.text().includes('3 pages') && !d.text().includes('notes.pdf'))
    expect(meta).toBeTruthy()
    await meta!.trigger('click')
    expect(w.emitted('select')).toBeTruthy()
    expect(w.emitted('select')![0][0]).toMatchObject({ id: 11 })
  })

  it('emits select when the filename line is clicked', async () => {
    const w = mountRow({ doc: docObj() })
    await w.get('[data-testid="doc-row"]').trigger('click')
    expect(w.emitted('select')).toHaveLength(1)
  })

  it('is keyboard operable as a button', async () => {
    const w = mountRow({ doc: docObj() })
    const row = w.get('[data-testid="doc-row"]')
    expect(row.attributes('role')).toBe('button')
    expect(row.attributes('tabindex')).toBe('0')

    await row.trigger('keydown', { key: 'Enter' })
    expect(w.emitted('select')).toHaveLength(1)
    await row.trigger('keydown', { key: ' ' })
    expect(w.emitted('select')).toHaveLength(2)
  })

  it('renders the uploader chip as plain text, never a link', () => {
    // A RouterLink inside the row would navigate off the Space page — and a link
    // inside a role=button is a nested-interactive trap.
    const w = mountRow({ doc: docObj() })
    expect(w.findComponent(RouterLinkStub).exists()).toBe(false)
    expect(w.find('a').exists()).toBe(false)
  })

  it('Move and Delete do not also open the document', async () => {
    const w = mountRow({ doc: docObj(), canManage: true })
    await w.get('[aria-label="Move document to another folder"]').trigger('click')
    expect(w.emitted('move')).toBeTruthy()
    expect(w.emitted('select')).toBeFalsy()

    await w.get('[aria-label="Delete document"]').trigger('click')
    expect(w.emitted('delete')).toBeTruthy()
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

/**
 * fixes-v5 #3(d). Nothing is `disabled` any more — a click on a non-openable
 * document has to say something rather than silently doing nothing.
 */
describe('DocumentRow — non-completed documents answer the click', () => {
  it('a still-processing document does not select, but surfaces a hint', async () => {
    const w = mountRow({ doc: docObj({ status: 'processing' }) })
    const row = w.get('[data-testid="doc-row"]')
    expect(row.attributes('aria-disabled')).toBe('true')
    // No `disabled` attribute anywhere — that is what swallowed the click before.
    expect(w.find('[data-testid="doc-hint"]').exists()).toBe(false)

    await row.trigger('click')
    expect(w.emitted('select')).toBeFalsy()
    const hint = w.get('[data-testid="doc-hint"]')
    expect(hint.text()).toContain('Still processing')
  })

  it('a failed document routes the click straight at re-ingest', async () => {
    const w = mountRow({ doc: docObj({ status: 'failed', error_message: 'boom' }), canManage: true })
    await w.get('[data-testid="doc-row"]').trigger('click')
    expect(w.emitted('select')).toBeFalsy()
    expect(w.emitted('reingest')).toHaveLength(1)
  })

  it('a failed document a viewer cannot retry explains itself instead', async () => {
    const w = mountRow({ doc: docObj({ status: 'failed' }), canManage: false })
    await w.get('[data-testid="doc-row"]').trigger('click')
    expect(w.emitted('reingest')).toBeFalsy()
    expect(w.get('[data-testid="doc-hint"]').text()).toContain('Processing failed')
  })
})

/** fixes-v5 #9 — the per-document visibility toggle (ORCHESTRATOR C2 wording). */
describe('DocumentRow — visibility toggle', () => {
  it('renders no toggle for actors the backend would 403', () => {
    const w = mountRow({ doc: docObj(), canToggleVisibility: false })
    expect(w.find('[data-testid="visibility-toggle"]').exists()).toBe(false)
  })

  it('toggles without selecting the row, and carries the C2 help text', async () => {
    const w = mountRow({ doc: docObj({ is_global: false }), canToggleVisibility: true })
    const toggle = w.get('[data-testid="visibility-toggle"]')
    expect(toggle.attributes('aria-label')).toBe('Members only')
    expect(toggle.attributes('title')).toContain('Everyone who joins this space can see it.')

    await toggle.trigger('click')
    expect(w.emitted('toggle-visibility')).toHaveLength(1)
    expect(w.emitted('select')).toBeFalsy()
  })

  it('reflects the public state with the visitors wording', () => {
    const w = mountRow({ doc: docObj({ is_global: true }), canToggleVisibility: true })
    const toggle = w.get('[data-testid="visibility-toggle"]')
    expect(toggle.attributes('aria-label')).toBe('Visible to visitors')
    expect(toggle.attributes('title')).toContain('without joining')
  })

  it('never says "Private" or "Only me" about a document', () => {
    const html = mountRow({ doc: docObj({ is_global: false }), canToggleVisibility: true }).html()
    expect(html).not.toMatch(/Only me/i)
    expect(html).not.toMatch(/\bPrivate\b/)
  })
})
