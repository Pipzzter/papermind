import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import SpaceFilters from '../SpaceFilters.vue'
import type { SpaceFilterState } from '../librarySpaces'

function mountFilters(overrides: Partial<SpaceFilterState & { total: number; shown: number }> = {}) {
  return mount(SpaceFilters, {
    props: {
      search: '',
      visibility: 'all',
      membership: 'all',
      hasDocuments: false,
      sort: 'name',
      total: 5,
      shown: 5,
      ...overrides,
    },
  })
}

describe('SpaceFilters', () => {
  it('emits update:visibility when a visibility segment is clicked', async () => {
    const w = mountFilters()
    const buttons = w.get('[aria-label="Filter by visibility"]').findAll('button')
    await buttons[2]!.trigger('click') // "Public"
    expect(w.emitted('update:visibility')?.[0]).toEqual(['public'])
  })

  it('emits update:membership when a membership segment is clicked', async () => {
    const w = mountFilters()
    const buttons = w.get('[aria-label="Filter by membership"]').findAll('button')
    await buttons[1]!.trigger('click') // "Owned"
    expect(w.emitted('update:membership')?.[0]).toEqual(['owned'])
  })

  it('emits update:hasDocuments when the toggle is pressed', async () => {
    const w = mountFilters()
    const toggle = w.findAll('button').find((b) => b.text().includes('Has documents'))!
    await toggle.trigger('click')
    expect(w.emitted('update:hasDocuments')?.[0]).toEqual([true])
  })

  it('emits update:search on input', async () => {
    const w = mountFilters()
    await w.get('input[type="search"]').setValue('algebra')
    expect(w.emitted('update:search')?.[0]).toEqual(['algebra'])
  })

  it('emits update:sort when the select changes', async () => {
    const w = mountFilters()
    await w.get('select').setValue('newest')
    expect(w.emitted('update:sort')?.[0]).toEqual(['newest'])
  })

  it('shows a Clear control only when a filter is active', () => {
    expect(
      mountFilters().findAll('button').some((b) => b.text().trim() === 'Clear'),
    ).toBe(false)
    expect(
      mountFilters({ search: 'x' }).findAll('button').some((b) => b.text().trim() === 'Clear'),
    ).toBe(true)
  })

  it('renders the result count', () => {
    expect(mountFilters({ total: 8, shown: 3 }).text()).toContain('Showing 3 of 8')
  })
})
