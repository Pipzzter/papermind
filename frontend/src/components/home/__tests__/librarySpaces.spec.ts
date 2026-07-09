import { describe, it, expect } from 'vitest'
import type { Subject } from '@/types'
import {
  DEFAULT_FILTERS,
  mergeSpaces,
  filterSpaces,
  sortSpaces,
  applyFilters,
  groupSpaces,
  hasActiveFilters,
  type SpaceFilterState,
} from '../librarySpaces'

function makeSpace(id: number, overrides: Partial<Subject> = {}): Subject {
  return {
    id,
    name: `Space ${id}`,
    slug: `space-${id}`,
    description: null,
    created_at: '2026-01-01T00:00:00Z',
    document_count: 0,
    is_global: false,
    is_owner: true,
    member_count: 0,
    owner_username: `owner-${id}`,
    is_subscribed: false,
    ...overrides,
  }
}

function filters(overrides: Partial<SpaceFilterState> = {}): SpaceFilterState {
  return { ...DEFAULT_FILTERS, ...overrides }
}

describe('mergeSpaces', () => {
  it('dedupes by id (owned-public appears in both lists)', () => {
    const ownedPublic = makeSpace(1, { is_owner: true, is_global: true })
    const mine = [ownedPublic, makeSpace(2, { is_global: false })]
    const pub = [makeSpace(1, { is_owner: true, is_global: true }), makeSpace(3, { is_owner: false, is_global: true })]

    const merged = mergeSpaces(mine, pub)
    expect(merged.map((s) => s.id).sort()).toEqual([1, 2, 3])
  })

  it('prefers the entry from `mine` when an id is in both', () => {
    // A subscribed community space: `mine` has is_subscribed=true, pub may differ.
    const mine = [makeSpace(5, { is_owner: false, is_global: true, is_subscribed: true })]
    const pub = [makeSpace(5, { is_owner: false, is_global: true, is_subscribed: false })]
    const merged = mergeSpaces(mine, pub)
    expect(merged).toHaveLength(1)
    expect(merged[0]!.is_subscribed).toBe(true)
  })

  it('keeps community-only spaces from the public list', () => {
    const merged = mergeSpaces([], [makeSpace(9, { is_owner: false, is_global: true })])
    expect(merged).toHaveLength(1)
    expect(merged[0]!.id).toBe(9)
  })
})

describe('filterSpaces — search', () => {
  const spaces = [
    makeSpace(1, { name: 'Linear Algebra', description: 'vectors and matrices' }),
    makeSpace(2, { name: 'Organic Chemistry', description: null }),
    makeSpace(3, { name: 'History', description: 'the French revolution' }),
  ]

  it('matches on name (case-insensitive)', () => {
    expect(filterSpaces(spaces, filters({ search: 'algebra' })).map((s) => s.id)).toEqual([1])
    expect(filterSpaces(spaces, filters({ search: 'ALGEBRA' })).map((s) => s.id)).toEqual([1])
  })

  it('matches on description', () => {
    expect(filterSpaces(spaces, filters({ search: 'revolution' })).map((s) => s.id)).toEqual([3])
  })

  it('empty/whitespace query matches everything', () => {
    expect(filterSpaces(spaces, filters({ search: '   ' }))).toHaveLength(3)
  })

  it('no match yields an empty list', () => {
    expect(filterSpaces(spaces, filters({ search: 'zzz' }))).toHaveLength(0)
  })
})

describe('filterSpaces — visibility', () => {
  const spaces = [
    makeSpace(1, { is_global: false }),
    makeSpace(2, { is_global: true }),
  ]
  it('private keeps only non-global', () => {
    expect(filterSpaces(spaces, filters({ visibility: 'private' })).map((s) => s.id)).toEqual([1])
  })
  it('public keeps only global', () => {
    expect(filterSpaces(spaces, filters({ visibility: 'public' })).map((s) => s.id)).toEqual([2])
  })
  it('all keeps both', () => {
    expect(filterSpaces(spaces, filters({ visibility: 'all' }))).toHaveLength(2)
  })
})

describe('filterSpaces — membership', () => {
  const spaces = [
    makeSpace(1, { is_owner: true }),
    makeSpace(2, { is_owner: false, is_subscribed: true }),
    makeSpace(3, { is_owner: false, is_subscribed: false }),
  ]
  it('owned keeps only spaces you own', () => {
    expect(filterSpaces(spaces, filters({ membership: 'owned' })).map((s) => s.id)).toEqual([1])
  })
  it('added keeps only subscribed community spaces', () => {
    expect(filterSpaces(spaces, filters({ membership: 'added' })).map((s) => s.id)).toEqual([2])
  })
  it('all keeps everything', () => {
    expect(filterSpaces(spaces, filters({ membership: 'all' }))).toHaveLength(3)
  })
})

describe('filterSpaces — hasDocuments', () => {
  const spaces = [makeSpace(1, { document_count: 0 }), makeSpace(2, { document_count: 3 })]
  it('keeps only spaces with documents when enabled', () => {
    expect(filterSpaces(spaces, filters({ hasDocuments: true })).map((s) => s.id)).toEqual([2])
  })
  it('keeps all when disabled', () => {
    expect(filterSpaces(spaces, filters({ hasDocuments: false }))).toHaveLength(2)
  })
})

describe('sortSpaces', () => {
  const spaces = [
    makeSpace(1, { name: 'Beta', document_count: 1, member_count: 5, created_at: '2026-01-02T00:00:00Z' }),
    makeSpace(2, { name: 'alpha', document_count: 9, member_count: 2, created_at: '2026-03-01T00:00:00Z' }),
    makeSpace(3, { name: 'Gamma', document_count: 4, member_count: 5, created_at: '2026-02-01T00:00:00Z' }),
  ]

  it('name is A–Z, case-insensitive', () => {
    expect(sortSpaces(spaces, 'name').map((s) => s.name)).toEqual(['alpha', 'Beta', 'Gamma'])
  })
  it('documents is most-first', () => {
    expect(sortSpaces(spaces, 'documents').map((s) => s.id)).toEqual([2, 3, 1])
  })
  it('members is most-first with name tiebreak', () => {
    // ids 1 & 3 both have 5 members -> tiebreak by name: Beta before Gamma.
    expect(sortSpaces(spaces, 'members').map((s) => s.id)).toEqual([1, 3, 2])
  })
  it('newest is most-recent-first', () => {
    expect(sortSpaces(spaces, 'newest').map((s) => s.id)).toEqual([2, 3, 1])
  })
  it('does not mutate the input array', () => {
    const input = [...spaces]
    sortSpaces(input, 'documents')
    expect(input.map((s) => s.id)).toEqual([1, 2, 3])
  })
})

describe('applyFilters', () => {
  it('filters then sorts', () => {
    const spaces = [
      makeSpace(1, { name: 'Public A', is_global: true, document_count: 2 }),
      makeSpace(2, { name: 'Private B', is_global: false, document_count: 9 }),
      makeSpace(3, { name: 'Public C', is_global: true, document_count: 5 }),
    ]
    const result = applyFilters(spaces, filters({ visibility: 'public', sort: 'documents' }))
    expect(result.map((s) => s.id)).toEqual([3, 1])
  })
})

describe('groupSpaces', () => {
  it('splits into privateOwned / publicOwned / community', () => {
    const spaces = [
      makeSpace(1, { is_owner: true, is_global: false }),
      makeSpace(2, { is_owner: true, is_global: true }),
      makeSpace(3, { is_owner: false, is_global: true }),
    ]
    const g = groupSpaces(spaces)
    expect(g.privateOwned.map((s) => s.id)).toEqual([1])
    expect(g.publicOwned.map((s) => s.id)).toEqual([2])
    expect(g.community.map((s) => s.id)).toEqual([3])
  })
})

describe('hasActiveFilters', () => {
  it('is false for defaults', () => {
    expect(hasActiveFilters(DEFAULT_FILTERS)).toBe(false)
  })
  it('ignores the sort key (sort is not a "filter")', () => {
    expect(hasActiveFilters(filters({ sort: 'newest' }))).toBe(false)
  })
  it('is true when any facet is set', () => {
    expect(hasActiveFilters(filters({ search: 'x' }))).toBe(true)
    expect(hasActiveFilters(filters({ visibility: 'public' }))).toBe(true)
    expect(hasActiveFilters(filters({ membership: 'owned' }))).toBe(true)
    expect(hasActiveFilters(filters({ hasDocuments: true }))).toBe(true)
  })
})
