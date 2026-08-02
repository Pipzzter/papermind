import { describe, it, expect } from 'vitest'
import type { ConversationSummary, Subject } from '@/types'
import {
  buildPageItems,
  buildSpaceItems,
  buildConversationItems,
  fuzzyMatch,
  filterAndGroup,
  flattenGroups,
} from '../useQuickSwitcher'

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
    owner_username: 'ana',
    ...overrides,
  }
}

function makeConv(id: number, overrides: Partial<ConversationSummary> = {}): ConversationSummary {
  return {
    id,
    subject_id: 1,
    subject_name: 'Linear Algebra',
    title: `Conversation ${id}`,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    ...overrides,
  }
}

describe('buildPageItems', () => {
  it('always includes the core nav pages', () => {
    const ids = buildPageItems(null).map((i) => i.to)
    expect(ids).toEqual(['/', '/library', '/chat', '/settings'])
  })
  it('labels /library "Discover" and has no standalone Study page', () => {
    const items = buildPageItems(null)
    expect(items.find((i) => i.to === '/library')?.label).toBe('Discover')
    expect(items.some((i) => i.to === '/study')).toBe(false)
  })
  it('adds "View as public" only when a handle is present', () => {
    expect(buildPageItems(null).some((i) => i.id === 'page-profile')).toBe(false)
    const withHandle = buildPageItems('ada')
    const profile = withHandle.find((i) => i.id === 'page-profile')
    expect(profile?.to).toBe('/u/ada')
    // Same phrase as the user menu, the identity card and settings (v5 #2/#6).
    expect(profile?.label).toBe('View as public')
  })
})

describe('buildSpaceItems', () => {
  it('links each space to its canonical Space page', () => {
    const items = buildSpaceItems([makeSpace(1, { name: 'Physics', slug: 'physics' })])
    expect(items[0]!.to).toBe('/space/ana/physics')
    expect(items[0]!.group).toBe('spaces')
  })
  it('falls back to the library when the owner has no handle', () => {
    const items = buildSpaceItems([makeSpace(2, { owner_username: null })])
    expect(items[0]!.to).toBe('/library')
  })
})

describe('buildConversationItems', () => {
  const subjects = [makeSpace(1, { slug: 'linear-algebra', owner_username: 'ana' })]
  it('deep-links the conversation into its space chat (?c=)', () => {
    const items = buildConversationItems([makeConv(7, { subject_id: 1 })], subjects)
    expect(items[0]!.to).toBe('/chat/ana/linear-algebra?c=7')
    expect(items[0]!.sublabel).toBe('Linear Algebra')
  })
  it('falls back to /chat when the space is unknown', () => {
    const items = buildConversationItems([makeConv(8, { subject_id: 999 })], subjects)
    expect(items[0]!.to).toBe('/chat')
  })
  it('uses "Untitled chat" for a null title', () => {
    const items = buildConversationItems([makeConv(9, { title: null })], subjects)
    expect(items[0]!.label).toBe('Untitled chat')
  })
})

describe('fuzzyMatch', () => {
  it('matches subsequences case-insensitively', () => {
    expect(fuzzyMatch('lib', 'Library')).toBe(true)
    expect(fuzzyMatch('lnr', 'Linear')).toBe(true)
    expect(fuzzyMatch('', 'anything')).toBe(true)
  })
  it('rejects non-subsequences', () => {
    expect(fuzzyMatch('xyz', 'Library')).toBe(false)
    expect(fuzzyMatch('library', 'Linear Algebra')).toBe(false)
  })
})

describe('filterAndGroup', () => {
  const items = [
    ...buildPageItems('ada'),
    ...buildSpaceItems([makeSpace(1, { name: 'Physics', slug: 'physics' })]),
    ...buildConversationItems([makeConv(3, { title: 'Photons' })], [makeSpace(1)]),
  ]

  it('groups matches in the fixed order (pages, spaces, conversations)', () => {
    const groups = filterAndGroup(items, '')
    expect(groups.map((g) => g.key)).toEqual(['pages', 'spaces', 'conversations'])
  })

  it('omits groups with no matches', () => {
    const groups = filterAndGroup(items, 'physics')
    // "physics" hits only the Space (not any page or conversation).
    expect(groups.map((g) => g.key)).toEqual(['spaces'])
    expect(flattenGroups(groups)).toHaveLength(1)
    expect(flattenGroups(groups)[0]!.label).toBe('Physics')
  })

  it('matches on the sublabel too (space name behind a conversation)', () => {
    const groups = filterAndGroup(items, 'photons')
    expect(groups.map((g) => g.key)).toEqual(['conversations'])
  })
})
