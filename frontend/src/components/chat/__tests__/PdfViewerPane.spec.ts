import { describe, it, expect, beforeAll, beforeEach, afterEach, vi } from 'vitest'
import { mount, flushPromises, type VueWrapper } from '@vue/test-utils'

vi.mock('@/api/services', () => ({
  documentsApi: {
    getPageImageObjectUrl: vi.fn(),
    getFileObjectUrl: vi.fn(),
  },
}))

import { documentsApi } from '@/api/services'
import PdfViewerPane from '../PdfViewerPane.vue'
import {
  computeDisplayWidth,
  cssWidthAtScale,
  dpiForScale,
  MAX_SCALE,
  MIN_SCALE,
} from '../useDocumentZoom'
import type { DocumentInfo } from '@/types'

/** A4 at the backend's 200 DPI render: 8.27in × 11.69in. */
const A4_W = 1654
const A4_H = 2339

const ZOOM_KEY = 'papermind_pdf_zoom'

function makeDoc(overrides: Partial<DocumentInfo> = {}): DocumentInfo {
  return {
    id: 7,
    subject_id: 1,
    filename: 'thesis.pdf',
    total_pages: 12,
    uploaded_at: '2026-01-01T00:00:00Z',
    is_global: false,
    owner_id: 1,
    folder_id: null,
    file_type: 'pdf',
    status: 'completed',
    page_count: 12,
    pages_processed: 12,
    error_message: null,
    ingested_at: '2026-01-01T00:01:00Z',
    ...overrides,
  }
}

beforeAll(() => {
  // jsdom doesn't implement the object-URL API; define it before spying so the
  // spy has something to replace. `defineProperty` keeps this type-clean —
  // `URL.revokeObjectURL` is a readonly static in lib.dom.
  if (!('revokeObjectURL' in URL)) {
    Object.defineProperty(URL, 'revokeObjectURL', {
      value: () => {},
      configurable: true,
      writable: true,
    })
  }
  vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
})

const mounted: VueWrapper[] = []

async function mountPane(page = 0) {
  const wrapper = mount(PdfViewerPane, {
    props: { document: makeDoc(), page },
    attachTo: document.body,
  })
  mounted.push(wrapper)
  await flushPromises()
  return wrapper
}

/**
 * Give the pane a real box and a decoded A4 page. jsdom reports 0 for every
 * layout metric, so the sizes the zoom model measures have to be planted.
 */
async function layout(wrapper: VueWrapper, containerW = 700, containerH = 900) {
  const scroll = wrapper.get('[data-testid="pdf-scroll"]').element
  Object.defineProperty(scroll, 'clientWidth', { value: containerW, configurable: true })
  Object.defineProperty(scroll, 'clientHeight', { value: containerH, configurable: true })
  const img = wrapper.get('[data-testid="pdf-page-image"]')
  Object.defineProperty(img.element, 'naturalWidth', { value: A4_W, configurable: true })
  Object.defineProperty(img.element, 'naturalHeight', { value: A4_H, configurable: true })
  await img.trigger('load')
  return img
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  ;(documentsApi.getPageImageObjectUrl as ReturnType<typeof vi.fn>).mockResolvedValue('blob:page')
})

afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount()
  document.body.innerHTML = ''
})

// ============================================================
// The arithmetic (pure — no DOM needed)
// ============================================================
describe('zoom sizing arithmetic', () => {
  const base = { naturalW: A4_W, naturalH: A4_H, dpi: 200, gutter: 32 }

  it('fit-page shows the WHOLE page: height-bound in a tall-ish pane', () => {
    // 900 - 32 = 868 of height; A4 at 1:√2 is 868 * 1654/2339 = 613.8 wide,
    // which fits inside the 668 of available width, so height wins.
    const width = computeDisplayWidth({
      ...base,
      mode: { kind: 'fit-page' },
      containerW: 700,
      containerH: 900,
    })
    expect(Math.round(width)).toBe(614)
    // …and the resulting page height is exactly the space available.
    expect(Math.round(width * (A4_H / A4_W))).toBe(868)
  })

  it('fit-page falls back to the width when the pane is short and wide', () => {
    const width = computeDisplayWidth({
      ...base,
      mode: { kind: 'fit-page' },
      containerW: 500,
      containerH: 2000,
    })
    expect(Math.round(width)).toBe(468) // 500 - 32 gutters
  })

  it('fit-width spans the pane minus its gutters', () => {
    expect(
      computeDisplayWidth({ ...base, mode: { kind: 'fit-width' }, containerW: 700, containerH: 400 }),
    ).toBe(668)
  })

  it('100% is a real A4 page, not a poster', () => {
    // 1654 device px at 200 DPI is 8.27in; at CSS's 96px/in that's 794 CSS px —
    // A4 at actual size. Rendering the 200-DPI bitmap 1:1 would be 17in wide.
    expect(Math.round(cssWidthAtScale(A4_W, 200, 1))).toBe(794)
    expect(Math.round(cssWidthAtScale(A4_W, 200, 1) * (A4_H / A4_W))).toBe(1123)
    // A 300-DPI re-render of the same page is the same size on screen.
    expect(Math.round(cssWidthAtScale(2481, 300, 1))).toBe(794)
  })

  it('scale mode ignores the container and clamps to 0.25 – 5', () => {
    const at = (value: number) =>
      computeDisplayWidth({ ...base, mode: { kind: 'scale', value }, containerW: 700, containerH: 900 })
    expect(Math.round(at(2))).toBe(1588)
    expect(Math.round(at(99))).toBe(Math.round(cssWidthAtScale(A4_W, 200, MAX_SCALE)))
    expect(Math.round(at(0.01))).toBe(Math.round(cssWidthAtScale(A4_W, 200, MIN_SCALE)))
  })

  it('asks the server for more pixels only once zooming past 150%', () => {
    expect(dpiForScale(1)).toBe(200)
    expect(dpiForScale(1.5)).toBe(200)
    expect(dpiForScale(2)).toBe(300)
    expect(dpiForScale(4)).toBe(400)
  })
})

// ============================================================
// The pane
// ============================================================
describe('PdfViewerPane — zoom controls', () => {
  it('defaults to fit-page and sizes the page to the box', async () => {
    const wrapper = await mountPane()
    expect(wrapper.get('[data-testid="zoom-level"]').text()).toBe('Fit page')

    const img = await layout(wrapper)
    expect(img.attributes('style')).toContain('width: 614px')
    // The 768px cap that made an A4 page unreadable is gone.
    expect(wrapper.html()).not.toContain('max-w-3xl')
  })

  it('walks the step ladder on zoom in and clamps at 500%', async () => {
    const wrapper = await mountPane()
    const zoomIn = wrapper.get('[data-testid="zoom-in"]')
    const level = wrapper.get('[data-testid="zoom-level"]')

    for (const expected of ['125%', '150%', '200%', '300%', '400%', '500%']) {
      await zoomIn.trigger('click')
      expect(level.text()).toBe(expected)
    }

    // Clamped: the button is now disabled and a further click is a no-op.
    expect(zoomIn.attributes('disabled')).toBeDefined()
    await zoomIn.trigger('click')
    expect(level.text()).toBe('500%')
  })

  it('walks back down on zoom out', async () => {
    const wrapper = await mountPane()
    await wrapper.get('[data-testid="zoom-in"]').trigger('click') // 125%
    await wrapper.get('[data-testid="zoom-out"]').trigger('click')
    expect(wrapper.get('[data-testid="zoom-level"]').text()).toBe('100%')
  })

  it('persists the mode to localStorage and restores it', async () => {
    const wrapper = await mountPane()
    await wrapper.get('[data-testid="zoom-in"]').trigger('click')
    expect(JSON.parse(localStorage.getItem(ZOOM_KEY) ?? '{}')).toEqual({
      kind: 'scale',
      value: 1.25,
    })

    wrapper.unmount()
    mounted.pop()
    const restored = await mountPane()
    expect(restored.get('[data-testid="zoom-level"]').text()).toBe('125%')
  })

  it('ignores a corrupt stored mode', async () => {
    localStorage.setItem(ZOOM_KEY, 'not json')
    const wrapper = await mountPane()
    expect(wrapper.get('[data-testid="zoom-level"]').text()).toBe('Fit page')
  })

  it('switches to fit-width from the preset menu', async () => {
    const wrapper = await mountPane()
    await wrapper.get('[data-testid="zoom-level"]').trigger('click')
    const fitWidth = wrapper
      .findAll('[role="menuitemradio"]')
      .find((b) => b.text() === 'Fit width')
    expect(fitWidth).toBeDefined()
    await fitWidth!.trigger('click')

    expect(wrapper.get('[data-testid="zoom-level"]').text()).toBe('Fit width')
    const img = await layout(wrapper)
    expect(img.attributes('style')).toContain('width: 668px')
  })
})

/**
 * fixes-v5 #3(c). The skeleton was `aspect-[1/1.414] h-full w-auto` inside a
 * parent with only `min-h-full`: `h-full` resolved to `auto`, the flex item's
 * content-free base width was 0, and `aspect-ratio` made the height 0 to match.
 * It rendered at 0x0, so the pane looked blank for the entire 1-3s render — a
 * big part of why opening a document felt like nothing had happened.
 *
 * jsdom computes no layout (every `getBoundingClientRect` is 0), so the only
 * honest assertion available is on the resolved box the element declares. That
 * is exactly why the size moved from utility classes to an inline style: a class
 * list would prove nothing here, and did not.
 */
describe('PdfViewerPane — the loading skeleton has a real box', () => {
  /** Resolve a CSS length to px (rem = 16px), or 0 if absent/unparseable. */
  function px(value: string): number {
    const m = /^([\d.]+)(px|rem)$/.exec(value.trim())
    if (!m) return 0
    return parseFloat(m[1]) * (m[2] === 'rem' ? 16 : 1)
  }

  it('is not 0x0 while the page image loads', async () => {
    // Hold the image request open so the skeleton branch stays rendered.
    ;(documentsApi.getPageImageObjectUrl as ReturnType<typeof vi.fn>).mockReturnValue(
      new Promise(() => {}),
    )
    const wrapper = await mountPane()

    const skeleton = wrapper.get('[data-testid="pdf-skeleton"]').element as HTMLElement
    expect(px(skeleton.style.width)).toBeGreaterThan(0)
    expect(px(skeleton.style.minHeight)).toBeGreaterThan(0)
    // It can never overflow the pane, and its height is derived from A4, not
    // from a `h-full` that resolves to `auto`.
    expect(skeleton.style.maxWidth).toBe('100%')
    expect(skeleton.style.getPropertyValue('aspect-ratio').replace(/\s/g, '')).toBe('1/1.414')
    // The class that caused the collapse is gone.
    expect(skeleton.className).not.toContain('h-full')
  })
})

describe('PdfViewerPane — the things that must not regress', () => {
  it('keeps paging, the counter, and the ask-page gate', async () => {
    const wrapper = await mountPane(1)
    expect(wrapper.text()).toContain('2 / 12')

    await wrapper.get('[aria-label="Next page"]').trigger('click')
    expect(wrapper.emitted('update:page')?.[0]).toEqual([2])
    await wrapper.get('[aria-label="Previous page"]').trigger('click')
    expect(wrapper.emitted('update:page')?.[1]).toEqual([0])

    // A loaded page enables "Ask about this page".
    const ask = wrapper.findAll('button').find((b) => b.text().includes('Ask about this page'))
    expect(ask?.attributes('disabled')).toBeUndefined()
  })

  it('requests the page image at the default DPI (no query) on first load', async () => {
    await mountPane(3)
    expect(documentsApi.getPageImageObjectUrl).toHaveBeenCalledWith(7, 3, undefined)
  })

  it('emits toggle-maximize from the toolbar', async () => {
    const wrapper = await mountPane()
    await wrapper.get('[data-testid="pdf-maximize"]').trigger('click')
    expect(wrapper.emitted('toggle-maximize')).toHaveLength(1)
  })

  it('surfaces a load failure with a retry', async () => {
    ;(documentsApi.getPageImageObjectUrl as ReturnType<typeof vi.fn>).mockRejectedValueOnce(
      new Error('Network is down'),
    )
    const wrapper = await mountPane()
    expect(wrapper.text()).toContain('Network is down')

    const retry = wrapper.findAll('button').find((b) => b.text() === 'Retry')
    await retry!.trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="pdf-page-image"]').exists()).toBe(true)
  })
})
