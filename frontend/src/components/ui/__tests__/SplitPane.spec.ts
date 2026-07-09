import { describe, it, expect, beforeEach } from 'vitest'
import { mount } from '@vue/test-utils'
import SplitPane from '../SplitPane.vue'

const KEY = 'pm_test_split'

function mountPane(props: Record<string, unknown> = {}) {
  return mount(SplitPane, {
    props: { storageKey: KEY, ...props },
    slots: { left: '<div>L</div>', right: '<div>R</div>' },
  })
}

function leftWidth(w: ReturnType<typeof mountPane>): string | undefined {
  return w.find('[data-pane="left"]').attributes('style')
}

beforeEach(() => {
  localStorage.clear()
})

describe('SplitPane', () => {
  it('uses the initial pct when nothing is stored', () => {
    expect(leftWidth(mountPane({ initial: 40 }))).toContain('width: 40%')
  })

  it('reads a persisted pct from localStorage', () => {
    localStorage.setItem(KEY, '55')
    expect(leftWidth(mountPane())).toContain('width: 55%')
  })

  it('clamps a too-large stored value down to max', () => {
    localStorage.setItem(KEY, '90')
    expect(leftWidth(mountPane({ min: 25, max: 65 }))).toContain('width: 65%')
  })

  it('clamps a too-small stored value up to min', () => {
    localStorage.setItem(KEY, '5')
    expect(leftWidth(mountPane({ min: 30 }))).toContain('width: 30%')
  })

  it('renders the right pane as the complement of the left', () => {
    localStorage.setItem(KEY, '40')
    const w = mountPane()
    expect(w.find('[data-pane="right"]').attributes('style')).toContain('width: 60%')
  })

  it('ArrowRight grows the left pane by the default step and persists', async () => {
    const w = mountPane({ initial: 42 })
    await w.find('[role="separator"]').trigger('keydown', { key: 'ArrowRight' })
    expect(leftWidth(w)).toContain('width: 46%')
    expect(localStorage.getItem(KEY)).toBe('46')
  })

  it('ArrowLeft shrinks the left pane', async () => {
    const w = mountPane({ initial: 42 })
    await w.find('[role="separator"]').trigger('keydown', { key: 'ArrowLeft' })
    expect(leftWidth(w)).toContain('width: 38%')
  })

  it('keyboard resize clamps at max and persists the clamped value', async () => {
    localStorage.setItem(KEY, '64')
    const w = mountPane({ max: 65 })
    await w.find('[role="separator"]').trigger('keydown', { key: 'ArrowRight' })
    expect(leftWidth(w)).toContain('width: 65%')
    expect(localStorage.getItem(KEY)).toBe('65')
  })

  it('exposes an ARIA separator with vertical orientation and aria values', () => {
    const sep = mountPane({ min: 25, max: 65, initial: 42 }).find('[role="separator"]')
    expect(sep.attributes('aria-orientation')).toBe('vertical')
    expect(sep.attributes('aria-valuemin')).toBe('25')
    expect(sep.attributes('aria-valuemax')).toBe('65')
    expect(sep.attributes('aria-valuenow')).toBe('42')
    expect(sep.attributes('tabindex')).toBe('0')
  })
})
