import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { defineComponent, h } from 'vue'
import { mount } from '@vue/test-utils'
import { greetingFor, useGreeting } from '../useGreeting'

describe('greetingFor buckets', () => {
  it('covers every boundary', () => {
    expect(greetingFor(0)).toBe('Good night')
    expect(greetingFor(4)).toBe('Good night')
    expect(greetingFor(5)).toBe('Good morning')
    expect(greetingFor(11)).toBe('Good morning')
    expect(greetingFor(12)).toBe('Good afternoon')
    expect(greetingFor(17)).toBe('Good afternoon')
    expect(greetingFor(18)).toBe('Good evening')
    expect(greetingFor(21)).toBe('Good evening')
    expect(greetingFor(22)).toBe('Good night')
    expect(greetingFor(23)).toBe('Good night')
  })

  it('degrades to a neutral greeting for an impossible hour', () => {
    expect(greetingFor(-1)).toBe('Hello')
    expect(greetingFor(24)).toBe('Hello')
    expect(greetingFor(Number.NaN)).toBe('Hello')
  })
})

const Host = defineComponent({
  setup() {
    const { greeting, todayLabel } = useGreeting()
    return () =>
      h('div', [
        h('span', { class: 'g' }, greeting.value),
        h('span', { class: 't' }, todayLabel.value),
      ])
  },
})

describe('useGreeting', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('reads the browser local clock on mount', () => {
    // Local-time constructor on purpose: the greeting is local, not UTC.
    vi.setSystemTime(new Date(2026, 6, 31, 9, 0, 0))
    const w = mount(Host)
    expect(w.find('.g').text()).toBe('Good morning')
    expect(w.find('.t').text()).toContain('July')
    w.unmount()
  })

  it('re-reads the clock on its 60s tick so an open tab does not go stale', async () => {
    vi.setSystemTime(new Date(2026, 6, 31, 11, 59, 30))
    const w = mount(Host)
    expect(w.find('.g').text()).toBe('Good morning')

    vi.advanceTimersByTime(60_000)
    await w.vm.$nextTick()
    expect(w.find('.g').text()).toBe('Good afternoon')
    w.unmount()
  })

  it('clears its interval on unmount', () => {
    vi.setSystemTime(new Date(2026, 6, 31, 9, 0, 0))
    const clearSpy = vi.spyOn(globalThis, 'clearInterval')
    mount(Host).unmount()
    expect(clearSpy).toHaveBeenCalled()
  })
})
