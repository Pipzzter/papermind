import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount } from '@vue/test-utils'
import SpaceFilterBar from '../SpaceFilterBar.vue'
import { defaultFilters, type SpaceFilterState } from '../spaceFilters'

function mountBar(over: Partial<SpaceFilterState> = {}, mode: 'mine' | 'discover' = 'mine') {
  return mount(SpaceFilterBar, {
    props: { modelValue: { ...defaultFilters(mode), ...over }, mode },
  })
}

describe('SpaceFilterBar search debounce', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('waits 250ms before emitting so the parent does not refetch per keystroke', async () => {
    const w = mountBar()
    const input = w.find('input[type="search"]')
    await input.setValue('lin')
    await input.setValue('line')
    expect(w.emitted('update:modelValue')).toBeUndefined()

    vi.advanceTimersByTime(250)
    const emits = w.emitted('update:modelValue')!
    expect(emits).toHaveLength(1)
    expect(emits[0][0]).toMatchObject({ q: 'line' })
  })

  it('flushes immediately on Enter', async () => {
    const w = mountBar()
    const input = w.find('input[type="search"]')
    await input.setValue('algebra')
    await input.trigger('keydown.enter')
    expect(w.emitted('update:modelValue')![0][0]).toMatchObject({ q: 'algebra' })
  })
})

describe('SpaceFilterBar controls', () => {
  it('emits a new object without mutating the incoming state', async () => {
    const state = defaultFilters('mine')
    const w = mount(SpaceFilterBar, { props: { modelValue: state, mode: 'mine' } })
    const publicBtn = w.findAll('button').find((b) => b.text() === 'Public')!
    await publicBtn.trigger('click')
    const next = w.emitted('update:modelValue')![0][0] as SpaceFilterState
    expect(next.visibility).toBe('public')
    expect(state.visibility).toBe('all')
    expect(next).not.toBe(state)
  })

  it('emits the chosen sort', async () => {
    const w = mountBar()
    await w.find('select').setValue('name')
    expect(w.emitted('update:modelValue')![0][0]).toMatchObject({ sort: 'name' })
  })

  it('offers the mode-specific sorts and hides the facets on discover', () => {
    const mine = mountBar()
    expect(mine.findAll('select option').map((o) => o.attributes('value'))).toEqual([
      'recent',
      'joined',
      'newest',
      'name',
    ])
    expect(mine.find('[aria-label="Filter by visibility"]').exists()).toBe(true)

    const discover = mountBar({}, 'discover')
    expect(discover.findAll('select option').map((o) => o.attributes('value'))).toEqual([
      'newest',
      'active',
      'members',
      'documents',
      'name',
    ])
    expect(discover.find('[aria-label="Filter by visibility"]').exists()).toBe(false)
    expect(discover.find('[aria-label="Filter by role"]').exists()).toBe(false)
  })

  it('shows Clear only when a filter is active and resets to the defaults', async () => {
    expect(
      mountBar()
        .findAll('button')
        .some((b) => b.text() === 'Clear'),
    ).toBe(false)

    const w = mountBar({ relation: 'owner', q: 'x' })
    const clear = w.findAll('button').find((b) => b.text() === 'Clear')!
    await clear.trigger('click')
    expect(w.emitted('update:modelValue')![0][0]).toEqual(defaultFilters('mine'))
  })

  it('renders the result count when given', () => {
    const w = mount(SpaceFilterBar, {
      props: { modelValue: defaultFilters('mine'), mode: 'mine', count: 1 },
    })
    expect(w.text()).toContain('1 space')
  })
})
