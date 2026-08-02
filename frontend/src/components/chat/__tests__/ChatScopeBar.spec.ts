/**
 * ChatScopeBar — the visible half of report #10.
 *
 * "Chat with a specific document / page / folder" failed on two counts: you
 * could not pick, and you could not SEE what you were in. So these tests are
 * mostly about what is on screen: the chip always reads something, it reads the
 * right thing for each of the four kinds, and a kind you cannot use says why
 * instead of quietly vanishing.
 */
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import ChatScopeBar from '../ChatScopeBar.vue'
import { documentScope, folderScope, pageScope, subjectScope } from '../chatScope'
import type { ChatScope, DocumentInfo, Folder } from '@/types'

function makeFolder(id: number, name: string): Folder {
  return { id, subject_id: 1, parent_id: null, name, created_at: '2026-01-01' }
}

function makeDoc(over: Partial<DocumentInfo> = {}): DocumentInfo {
  return {
    id: 11,
    subject_id: 1,
    filename: 'atlas.pdf',
    total_pages: 20,
    uploaded_at: '2026-01-01',
    is_global: false,
    owner_id: 1,
    folder_id: null,
    file_type: 'pdf',
    status: 'completed',
    page_count: 20,
    pages_processed: 20,
    error_message: null,
    ingested_at: '2026-01-01',
    ...over,
  }
}

function mountBar(props: Partial<InstanceType<typeof ChatScopeBar>['$props']> = {}) {
  return mount(ChatScopeBar, {
    props: {
      scope: subjectScope(),
      folders: [makeFolder(3, 'Week 1')],
      documents: [makeDoc()],
      openDocument: null,
      openPage: 0,
      ...props,
    } as InstanceType<typeof ChatScopeBar>['$props'],
  })
}

const chip = (w: ReturnType<typeof mountBar>) => w.get('[data-testid="chat-scope-chip"]')
const lastScope = (w: ReturnType<typeof mountBar>): ChatScope => {
  const events = w.emitted('update:scope') as ChatScope[][] | undefined
  return events![events!.length - 1]![0]
}

describe('ChatScopeBar — the chip', () => {
  it('reads "Whole space" by default and is never hidden', () => {
    const w = mountBar()
    expect(w.find('[data-testid="chat-scope-bar"]').exists()).toBe(true)
    expect(chip(w).text()).toContain('Whole space')
  })

  it('reads the folder name for a folder scope', () => {
    const w = mountBar({ scope: folderScope(makeFolder(3, 'Week 1')) })
    expect(chip(w).text()).toContain('Week 1')
  })

  it('reads the filename for a document scope', () => {
    const w = mountBar({ scope: documentScope(makeDoc()) })
    expect(chip(w).text()).toContain('atlas.pdf')
  })

  it('reads "filename · p.N" for a page scope, 1-based even though the wire is 0-based', () => {
    const scope = pageScope(makeDoc(), 6)
    expect(scope.page_number).toBe(6)
    const w = mountBar({ scope, openDocument: makeDoc(), openPage: 6 })
    expect(chip(w).text()).toContain('atlas.pdf · p.7')
  })

  it('offers "Clear" only once the scope is narrowed, and it widens back', async () => {
    const wide = mountBar()
    expect(wide.find('[data-testid="chat-scope-clear"]').exists()).toBe(false)

    const narrow = mountBar({ scope: documentScope(makeDoc()) })
    await narrow.get('[data-testid="chat-scope-clear"]').trigger('click')
    expect(lastScope(narrow)).toEqual(subjectScope())
  })
})

describe('ChatScopeBar — picking a scope', () => {
  it('picks a folder, with its name as the label', async () => {
    const w = mountBar()
    await chip(w).trigger('click')
    await w.get('[data-testid="chat-scope-kind-folder"]').trigger('click')

    expect(lastScope(w)).toEqual({
      kind: 'folder',
      folder_id: 3,
      document_id: null,
      page_number: null,
      label: 'Week 1',
    })
  })

  it('picks a document, with its filename as the label', async () => {
    const w = mountBar()
    await chip(w).trigger('click')
    await w.get('[data-testid="chat-scope-kind-document"]').trigger('click')

    expect(lastScope(w)).toEqual({
      kind: 'document',
      folder_id: null,
      document_id: 11,
      page_number: null,
      label: 'atlas.pdf',
    })
  })

  it('picks the page the viewer is showing, keeping the raw 0-based number', async () => {
    const doc = makeDoc()
    const w = mountBar({ openDocument: doc, openPage: 6 })
    await chip(w).trigger('click')
    await w.get('[data-testid="chat-scope-kind-page"]').trigger('click')

    const scope = lastScope(w)
    expect(scope.kind).toBe('page')
    expect(scope.document_id).toBe(11)
    expect(scope.page_number).toBe(6)
    expect(scope.label).toBe('atlas.pdf · p.7')
  })

  it('switching back to "Whole space" clears both ids', async () => {
    const w = mountBar({ scope: documentScope(makeDoc()) })
    await chip(w).trigger('click')
    await w.get('[data-testid="chat-scope-kind-subject"]').trigger('click')

    expect(lastScope(w)).toEqual(subjectScope())
  })
})

describe('ChatScopeBar — unavailable kinds explain themselves', () => {
  it('greys out "This page" for a NON-PDF document and says why', async () => {
    const w = mountBar({ openDocument: makeDoc({ file_type: 'markdown', filename: 'notes.md' }) })
    await chip(w).trigger('click')

    const page = w.get('[data-testid="chat-scope-kind-page"]')
    expect(page.attributes('disabled')).toBeDefined()
    expect(w.get('[data-testid="chat-scope-why-page"]').text()).toBe(
      'Page questions are available for PDFs.',
    )

    await page.trigger('click')
    expect(w.emitted('update:scope')).toBeUndefined()
  })

  it('greys out "This page" when no document is open, and says why', async () => {
    const w = mountBar({ openDocument: null })
    await chip(w).trigger('click')

    expect(w.get('[data-testid="chat-scope-kind-page"]').attributes('disabled')).toBeDefined()
    expect(w.get('[data-testid="chat-scope-why-page"]').text()).toContain('Open a document')
  })

  it('greys out folder/document when the space has none', async () => {
    const w = mountBar({ folders: [], documents: [] })
    await chip(w).trigger('click')

    expect(w.get('[data-testid="chat-scope-kind-folder"]').attributes('disabled')).toBeDefined()
    expect(w.get('[data-testid="chat-scope-kind-document"]').attributes('disabled')).toBeDefined()
    expect(w.get('[data-testid="chat-scope-why-folder"]').text()).toContain('no folders')
  })

  it('ignores documents that have not finished ingesting', async () => {
    const w = mountBar({ documents: [makeDoc({ status: 'processing' })] })
    await chip(w).trigger('click')
    expect(w.get('[data-testid="chat-scope-kind-document"]').attributes('disabled')).toBeDefined()
  })
})

describe('ChatScopeBar — the "Focus {filename}" offer (replaces the hijack)', () => {
  it('offers, but does NOT take, document scope while a document is open', () => {
    const w = mountBar({ openDocument: makeDoc() })
    const offer = w.get('[data-testid="chat-scope-focus-offer"]')

    expect(offer.text()).toContain('Chatting with the whole space')
    expect(offer.text()).toContain('Focus atlas.pdf')
    // Crucially: opening the document emitted nothing. The scope is untouched.
    expect(w.emitted('update:scope')).toBeUndefined()
    expect(chip(w).text()).toContain('Whole space')
  })

  it('takes one click to accept', async () => {
    const w = mountBar({ openDocument: makeDoc() })
    await w.get('[data-testid="chat-scope-focus-offer"] button').trigger('click')

    expect(lastScope(w)).toEqual(documentScope(makeDoc()))
  })

  it('names the current scope when it is a folder, not "the whole space"', () => {
    const w = mountBar({
      scope: folderScope(makeFolder(3, 'Week 1')),
      openDocument: makeDoc(),
    })
    expect(w.get('[data-testid="chat-scope-focus-offer"]').text()).toContain(
      'Chatting with “Week 1”',
    )
  })

  it('disappears once the scope already points at the open document', () => {
    const w = mountBar({ scope: documentScope(makeDoc()), openDocument: makeDoc() })
    expect(w.find('[data-testid="chat-scope-focus-offer"]').exists()).toBe(false)
  })
})
