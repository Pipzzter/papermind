import { describe, it, expect } from 'vitest'
import {
  DISCOVER_SORTS,
  MY_SPACE_SORTS,
  defaultFilters,
  hasActiveFilters,
  toQuery,
  type SpaceFilterState,
} from '../spaceFilters'
import type { DiscoverQuery, MySpacesQuery } from '@/types'

describe('defaultFilters', () => {
  it('starts pristine with the mode-specific default sort', () => {
    expect(defaultFilters('mine')).toEqual({
      q: '',
      sort: 'recent',
      visibility: 'all',
      relation: 'all',
    })
    expect(defaultFilters('discover')).toEqual({
      q: '',
      sort: 'newest',
      visibility: 'all',
      relation: 'all',
    })
  })

  it('returns a fresh object each call (callers mutate their copy)', () => {
    expect(defaultFilters('mine')).not.toBe(defaultFilters('mine'))
  })
})

describe('sort option lists', () => {
  it('exposes exactly the sorts the endpoints accept (ORCHESTRATOR C4)', () => {
    expect(MY_SPACE_SORTS.map((o) => o.value)).toEqual(['recent', 'joined', 'newest', 'name'])
    expect(DISCOVER_SORTS.map((o) => o.value)).toEqual([
      'newest',
      'active',
      'members',
      'documents',
      'name',
    ])
  })

  it('every option has a user-facing label', () => {
    for (const o of [...MY_SPACE_SORTS, ...DISCOVER_SORTS]) expect(o.label).toBeTruthy()
  })
})

describe('hasActiveFilters', () => {
  it('is false for the pristine state in both modes', () => {
    expect(hasActiveFilters(defaultFilters('mine'), 'mine')).toBe(false)
    expect(hasActiveFilters(defaultFilters('discover'), 'discover')).toBe(false)
  })

  it('ignores whitespace-only search', () => {
    const s: SpaceFilterState = { ...defaultFilters('mine'), q: '   ' }
    expect(hasActiveFilters(s, 'mine')).toBe(false)
  })

  it('detects a search term, a non-default sort and each facet', () => {
    expect(hasActiveFilters({ ...defaultFilters('mine'), q: 'algebra' }, 'mine')).toBe(true)
    expect(hasActiveFilters({ ...defaultFilters('mine'), sort: 'name' }, 'mine')).toBe(true)
    expect(hasActiveFilters({ ...defaultFilters('mine'), visibility: 'public' }, 'mine')).toBe(true)
    expect(hasActiveFilters({ ...defaultFilters('mine'), relation: 'owner' }, 'mine')).toBe(true)
  })

  it('does not count visibility/relation in discover mode (not rendered there)', () => {
    const s: SpaceFilterState = {
      ...defaultFilters('discover'),
      visibility: 'private',
      relation: 'owner',
    }
    expect(hasActiveFilters(s, 'discover')).toBe(false)
  })
})

describe('toQuery', () => {
  it('omits everything at its default so a pristine bar sends no params', () => {
    expect(toQuery(defaultFilters('mine'), 'mine')).toEqual({})
    expect(toQuery(defaultFilters('discover'), 'discover')).toEqual({})
  })

  it('trims the search term and drops a whitespace-only one', () => {
    expect(toQuery({ ...defaultFilters('mine'), q: '  algebra ' }, 'mine')).toEqual({
      q: 'algebra',
    })
    expect(toQuery({ ...defaultFilters('mine'), q: '   ' }, 'mine')).toEqual({})
  })

  it('emits only the non-default facets in mine mode', () => {
    const q = toQuery(
      { q: 'x', sort: 'joined', visibility: 'private', relation: 'member' },
      'mine',
    ) as MySpacesQuery
    expect(q).toEqual({ q: 'x', sort: 'joined', visibility: 'private', relation: 'member' })
  })

  it('never leaks visibility/relation into a discover query', () => {
    const q = toQuery(
      { q: '', sort: 'members', visibility: 'private', relation: 'owner' },
      'discover',
    ) as DiscoverQuery
    expect(q).toEqual({ sort: 'members' })
  })

  it('falls back to the mode default for an unknown sort value', () => {
    expect(toQuery({ ...defaultFilters('mine'), sort: 'bogus' }, 'mine')).toEqual({})
    expect(toQuery({ ...defaultFilters('discover'), sort: 'joined' }, 'discover')).toEqual({})
  })
})
