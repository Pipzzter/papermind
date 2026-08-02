import { describe, it, expect, afterEach, beforeAll, vi } from 'vitest'
import { mount, flushPromises, type VueWrapper } from '@vue/test-utils'

// Mock the API layer so no real fetches happen; each test sets return values.
vi.mock('@/api/services', () => ({
  documentsApi: {
    getFileObjectUrl: vi.fn(),
    getFileText: vi.fn(),
    getPageImageObjectUrl: vi.fn(),
  },
}))

import { documentsApi } from '@/api/services'
import DocumentViewer from '../DocumentViewer.vue'
import type { DocumentInfo, FileType } from '@/types'

// jsdom doesn't implement object URLs; the viewer revokes them on change/unmount.
beforeAll(() => {
  if (!('revokeObjectURL' in URL)) {
    // @ts-expect-error test stub
    URL.revokeObjectURL = () => {}
  }
  vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
})

function makeDoc(file_type: FileType, overrides: Partial<DocumentInfo> = {}): DocumentInfo {
  return {
    id: 1,
    subject_id: 1,
    filename: `doc.${file_type}`,
    total_pages: 1,
    uploaded_at: '2026-01-01T00:00:00Z',
    is_global: false,
    owner_id: 1,
    folder_id: null,
    file_type,
    status: 'completed',
    page_count: 1,
    pages_processed: 1,
    error_message: null,
    ingested_at: '2026-01-01T00:01:00Z',
    ...overrides,
  }
}

// Stub the PDF pane so the PDF branch doesn't fetch page images.
const PdfStub = { template: '<div data-testid="pdf-viewer" />' }

const mounted: VueWrapper[] = []
function mountViewer(doc: DocumentInfo) {
  const wrapper = mount(DocumentViewer, {
    props: { document: doc, page: 0 },
    global: { stubs: { PdfViewerPane: PdfStub } },
    attachTo: document.body,
  })
  mounted.push(wrapper)
  return wrapper
}

afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount()
  document.body.innerHTML = ''
  vi.clearAllMocks()
})

describe('DocumentViewer — renders by file_type (DECISIONS D7)', () => {
  it('delegates PDFs to PdfViewerPane', () => {
    const wrapper = mountViewer(makeDoc('pdf'))
    expect(wrapper.find('[data-testid="pdf-viewer"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="text-viewer"]').exists()).toBe(false)
  })

  it('renders an authenticated <img> for images', async () => {
    ;(documentsApi.getFileObjectUrl as ReturnType<typeof vi.fn>).mockResolvedValue('blob:img')
    const wrapper = mountViewer(makeDoc('image'))
    await flushPromises()

    expect(wrapper.find('[data-testid="image-viewer"]').exists()).toBe(true)
    expect(documentsApi.getFileObjectUrl).toHaveBeenCalledWith(1)
    const img = wrapper.find('img')
    expect(img.exists()).toBe(true)
    expect(img.attributes('src')).toBe('blob:img')
  })

  it('renders markdown into a .markdown container', async () => {
    ;(documentsApi.getFileText as ReturnType<typeof vi.fn>).mockResolvedValue('# Hello\n\nWorld')
    const wrapper = mountViewer(makeDoc('markdown'))
    await flushPromises()

    const md = wrapper.find('[data-testid="markdown-viewer"]')
    expect(md.exists()).toBe(true)
    expect(md.classes()).toContain('markdown')
    expect(md.html()).toContain('<h1>')
  })

  it('renders plain text in a <pre>', async () => {
    ;(documentsApi.getFileText as ReturnType<typeof vi.fn>).mockResolvedValue('line one\nline two')
    const wrapper = mountViewer(makeDoc('text'))
    await flushPromises()

    const pre = wrapper.find('[data-testid="text-viewer"]')
    expect(pre.exists()).toBe(true)
    expect(pre.text()).toContain('line one')
    // Non-PDF viewers never fetch page images.
    expect(documentsApi.getPageImageObjectUrl).not.toHaveBeenCalled()
  })
})

/**
 * fixes-v5 #3(c), the image-viewer half of the same bug as PdfViewerPane's
 * skeleton: `aspect-[3/4] h-full w-auto` inside a `min-h-full` flex parent
 * collapsed to 0x0, so the pane looked blank while the blob downloaded.
 * jsdom computes no layout, hence the assertion is on the declared box.
 */
describe('DocumentViewer — the image placeholder has a real box', () => {
  function px(value: string): number {
    const m = /^([\d.]+)(px|rem)$/.exec(value.trim())
    return m ? parseFloat(m[1]) * (m[2] === 'rem' ? 16 : 1) : 0
  }

  it('is not 0x0 while the image blob loads', async () => {
    // Never resolves: the placeholder branch stays on screen.
    ;(documentsApi.getFileObjectUrl as ReturnType<typeof vi.fn>).mockReturnValue(
      new Promise(() => {}),
    )
    const wrapper = mountViewer(makeDoc('image'))
    await flushPromises()

    const skeleton = wrapper.get('[data-testid="image-skeleton"]').element as HTMLElement
    expect(px(skeleton.style.width)).toBeGreaterThan(0)
    expect(px(skeleton.style.minHeight)).toBeGreaterThan(0)
    expect(skeleton.style.maxWidth).toBe('100%')
    expect(skeleton.style.getPropertyValue('aspect-ratio').replace(/\s/g, '')).toBe('3/4')
    expect(skeleton.className).not.toContain('h-full')
  })
})
