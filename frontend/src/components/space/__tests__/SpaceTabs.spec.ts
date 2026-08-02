import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import SpaceTabs from '../SpaceTabs.vue'
import type { Subject } from '@/types'

const h = vi.hoisted(() => ({ loadAll: vi.fn() }))

vi.mock('@/stores/study', () => ({ useStudyStore: () => ({ loadAll: h.loadAll }) }))

/** The four panes are irrelevant here — this spec is about prefetch timing. */
const paneStubs = Object.fromEntries(
  ['OverviewTab', 'LearnTab', 'ActivityTab', 'AboutTab'].map((name) => [
    name,
    { name, inheritAttrs: false, template: `<div class="${name}" />` },
  ]),
)

const SUBJECT = {
  id: 7,
  name: 'Physics',
  document_count: 3,
  member_count: 1,
} as unknown as Subject

function mountTabs(props: Record<string, unknown> = {}) {
  return mount(SpaceTabs, {
    props: { modelValue: 'overview', subject: SUBJECT, canViewActivity: true, ...props },
    global: { stubs: paneStubs },
  })
}

/** Find a tab button by its visible label. */
function tab(w: ReturnType<typeof mountTabs>, label: string) {
  return w.findAll('[role="tab"]').find((b) => b.text().startsWith(label))
}

beforeEach(() => {
  vi.useFakeTimers()
  h.loadAll.mockReset().mockResolvedValue(undefined)
})

afterEach(() => {
  vi.useRealTimers()
})

describe('SpaceTabs — Learn prefetch', () => {
  it('warms the study store on hover, before any click', async () => {
    const w = mountTabs()
    h.loadAll.mockClear() // ignore the idle schedule for this assertion

    await tab(w, 'Learn')?.trigger('mouseenter')
    expect(h.loadAll).toHaveBeenCalledWith(7)
    // Learn is still not the active tab — nothing was clicked.
    expect(w.props('modelValue')).toBe('overview')
  })

  it('also warms it on keyboard focus', async () => {
    const w = mountTabs()
    h.loadAll.mockClear()

    await tab(w, 'Learn')?.trigger('focus')
    expect(h.loadAll).toHaveBeenCalledWith(7)
  })

  it('does not prefetch when the pointer is on another tab', async () => {
    const w = mountTabs()
    h.loadAll.mockClear()

    await tab(w, 'Activity')?.trigger('mouseenter')
    await tab(w, 'About')?.trigger('mouseenter')
    expect(h.loadAll).not.toHaveBeenCalled()
  })

  it('prefetches on idle shortly after the page settles', async () => {
    mountTabs()
    expect(h.loadAll).not.toHaveBeenCalled()

    vi.advanceTimersByTime(1500)
    expect(h.loadAll).toHaveBeenCalledWith(7)
  })

  it('does not schedule an idle prefetch when Learn is already the active tab', () => {
    mountTabs({ modelValue: 'learn' })
    vi.advanceTimersByTime(5000)
    // LearnTab's own load covers this case; SpaceTabs must not double up.
    expect(h.loadAll).not.toHaveBeenCalled()
  })

  it('cancels the pending idle prefetch on unmount', () => {
    const w = mountTabs()
    w.unmount()
    vi.advanceTimersByTime(5000)
    expect(h.loadAll).not.toHaveBeenCalled()
  })

  it('keeps the lazy mount latch — Learn mounts only once selected', async () => {
    const w = mountTabs()
    vi.advanceTimersByTime(1500)
    await flushPromises()
    // Data was prefetched, but the expensive component is still not mounted.
    expect(h.loadAll).toHaveBeenCalled()
    expect(w.find('.LearnTab').exists()).toBe(false)

    await w.setProps({ modelValue: 'learn' })
    expect(w.find('.LearnTab').exists()).toBe(true)

    // …and it stays mounted (v-show) after switching away.
    await w.setProps({ modelValue: 'about' })
    expect(w.find('.LearnTab').exists()).toBe(true)
  })
})
