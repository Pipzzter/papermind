import { describe, it, expect } from 'vitest'
import { mount, RouterLinkStub } from '@vue/test-utils'
import MaterialsTab from '../MaterialsTab.vue'
import type { DocumentInfo, Folder } from '@/types'

function doc(
  id: number,
  filename: string,
  folderId: number | null = null,
  over: Partial<DocumentInfo> = {},
): DocumentInfo {
  return {
    id,
    filename,
    subject_id: 7,
    folder_id: folderId,
    total_pages: 3,
    status: 'completed',
    uploaded_at: '2026-03-01T00:00:00Z',
    file_type: 'pdf',
    is_global: false,
    owner_id: 1,
    ...over,
  } as DocumentInfo
}

const folders: Folder[] = [
  { id: 1, name: 'Lectures', subject_id: 7, parent_id: null } as Folder,
]
const documents = [doc(10, 'week1.pdf', 1), doc(11, 'week2.pdf', 1), doc(12, 'syllabus.md')]

function mountPane(props: Record<string, unknown> = {}) {
  return mount(MaterialsTab, {
    props: { subjectId: 7, documents, folders, loaded: true, ...props },
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
}

describe('MaterialsTab', () => {
  it('renders the folder tree by default', () => {
    const w = mountPane()
    expect(w.text()).toContain('Lectures')
    expect(w.findAll('[data-testid="doc-row"]').length).toBe(3)
  })

  it('filters client-side by filename and reports the match count', async () => {
    const w = mountPane()
    await w.find('input[type="search"]').setValue('week')

    expect(w.text()).toContain('2 matches')
    expect(w.findAll('[data-testid="doc-row"]').length).toBe(2)
    // A flat result list replaces the tree while filtering.
    expect(w.text()).not.toContain('Lectures')
  })

  it('shows an empty result message when nothing matches', async () => {
    const w = mountPane()
    await w.find('input[type="search"]').setValue('zzz')
    expect(w.text()).toContain('No material matches')
    expect(w.findAll('[data-testid="doc-row"]').length).toBe(0)
  })

  it('offers the upload affordance only to members', () => {
    expect(mountPane({ canManage: true }).find('[aria-label="Upload material"]').exists()).toBe(true)
    expect(mountPane({ canManage: false }).find('[aria-label="Upload material"]').exists()).toBe(
      false,
    )
  })
})

/**
 * fixes-v5 #3(b). `didInitExpand` was an instance latch that was never reset and
 * the component is not remounted between spaces, so space A's folders auto-
 * expanded and every space visited afterwards rendered fully collapsed — forcing
 * the "click the folder, then click the document" two-step the user reported.
 */
describe('MaterialsTab — folder expansion resets per space', () => {
  /** A folder row is expanded when its toggle reports aria-expanded="true". */
  function expandedNames(w: ReturnType<typeof mountPane>): string[] {
    return w
      .findAll('[aria-expanded="true"]')
      .map((b) => b.text().replace(/\d+$/, '').trim())
  }

  it('auto-expands the folders of the space it is showing', () => {
    expect(expandedNames(mountPane())).toEqual(['Lectures'])
  })

  it('re-auto-expands after a space→space navigation', async () => {
    const w = mountPane()
    expect(expandedNames(w)).toEqual(['Lectures'])

    const nextFolders: Folder[] = [
      { id: 42, name: 'Seminars', subject_id: 8, parent_id: null } as Folder,
    ]
    await w.setProps({
      subjectId: 8,
      folders: nextFolders,
      documents: [doc(50, 'intro.pdf', 42, { subject_id: 8 })],
    })

    // The new space's folder is open …
    expect(expandedNames(w)).toEqual(['Seminars'])
    // … and its document is therefore reachable in ONE click.
    expect(w.findAll('[data-testid="doc-row"]').length).toBe(1)
  })

  it('does not carry the previous space\'s expanded ids across', async () => {
    const w = mountPane()
    // Space 8 happens to reuse folder id 1 — the stale Set used to open it.
    await w.setProps({
      subjectId: 8,
      folders: [] as Folder[],
      documents: [] as DocumentInfo[],
    })
    expect(expandedNames(w)).toEqual([])
  })

  it('respects a manual collapse across a materials refresh', async () => {
    const w = mountPane()
    const toggle = w.get('[aria-expanded="true"]')
    await toggle.trigger('click')
    expect(expandedNames(w)).toEqual([])

    // A poll replaces the folders array with an equal-but-new one.
    await w.setProps({ folders: [{ ...folders[0] }] as Folder[] })
    expect(expandedNames(w)).toEqual([])
  })
})

/** fixes-v5 #9 — who gets the per-document visibility toggle. */
describe('MaterialsTab — visibility toggle gating', () => {
  const own = doc(12, 'syllabus.md', null, { owner_id: 5 })

  function rowsWithToggle(props: Record<string, unknown>) {
    const w = mountPane({ documents: [own], folders: [] as Folder[], ...props })
    return w.findAll('[data-testid="visibility-toggle"]').length
  }

  it('hides it entirely in a private space', () => {
    expect(rowsWithToggle({ subjectIsGlobal: false, isSpaceOwner: true, currentUserId: 5 })).toBe(0)
  })

  it('shows it to the document owner', () => {
    expect(rowsWithToggle({ subjectIsGlobal: true, isSpaceOwner: false, currentUserId: 5 })).toBe(1)
  })

  it('shows it to the space owner for someone else\'s document', () => {
    expect(rowsWithToggle({ subjectIsGlobal: true, isSpaceOwner: true, currentUserId: 99 })).toBe(1)
  })

  it('hides it from a member who owns neither', () => {
    expect(rowsWithToggle({ subjectIsGlobal: true, isSpaceOwner: false, currentUserId: 99 })).toBe(0)
  })
})
