/**
 * Pure client-side search / filter / sort helpers for the Knowledge Library
 * (Session 2 redesign). Kept framework-free so the logic is unit-testable in
 * isolation (see __tests__/librarySpaces.spec.ts) and the page just binds to it.
 *
 * The Library loads two endpoints — subjectsApi.list() (owned + subscribed) and
 * subjectsApi.listPublic() (all public spaces) — which OVERLAP: an owned space
 * that is published appears in both, and a subscribed community space appears in
 * both too. `mergeSpaces` dedupes them by id before any filtering/sorting.
 *
 * Terminology: user-facing we call a Subject a "Space" (DECISIONS D1); the data
 * type stays `Subject`.
 */
import type { Subject } from '@/types'

/** Visibility facet: all spaces, only private, or only public. */
export type VisibilityFilter = 'all' | 'private' | 'public'
/** Membership facet: all, spaces you own, or community spaces you added. */
export type MembershipFilter = 'all' | 'owned' | 'added'
/** Sort order for the visible spaces. */
export type SortKey = 'name' | 'documents' | 'members' | 'newest'

export interface SpaceFilterState {
  /** Free-text query matched against name + description (case-insensitive). */
  search: string
  visibility: VisibilityFilter
  membership: MembershipFilter
  /** When true, only spaces that have at least one document are kept. */
  hasDocuments: boolean
  sort: SortKey
}

/** The default (no-op) filter/sort state: everything, sorted A–Z by name. */
export const DEFAULT_FILTERS: SpaceFilterState = {
  search: '',
  visibility: 'all',
  membership: 'all',
  hasDocuments: false,
  sort: 'name',
}

/**
 * Merge the owned/subscribed list with the public list, deduping by id. An
 * owned-public space (and a subscribed community space) appears in BOTH source
 * lists; the entry from `mine` wins because it carries the caller's correct
 * `is_subscribed`/`is_owner` perspective.
 */
export function mergeSpaces(mine: Subject[], pub: Subject[]): Subject[] {
  const byId = new Map<number, Subject>()
  for (const s of mine) byId.set(s.id, s)
  for (const s of pub) if (!byId.has(s.id)) byId.set(s.id, s)
  return [...byId.values()]
}

/** True when a space matches the search query (empty query matches everything). */
function matchesSearch(space: Subject, query: string): boolean {
  const q = query.trim().toLowerCase()
  if (!q) return true
  const haystack = `${space.name} ${space.description ?? ''}`.toLowerCase()
  return haystack.includes(q)
}

function matchesVisibility(space: Subject, v: VisibilityFilter): boolean {
  if (v === 'private') return !space.is_global
  if (v === 'public') return space.is_global
  return true
}

function matchesMembership(space: Subject, m: MembershipFilter): boolean {
  if (m === 'owned') return space.is_owner
  // "added" = a community space (not owned) the user has subscribed to.
  if (m === 'added') return !space.is_owner && !!space.is_subscribed
  return true
}

/** Apply every filter facet (search, visibility, membership, has-documents). */
export function filterSpaces(spaces: Subject[], f: SpaceFilterState): Subject[] {
  return spaces.filter(
    (s) =>
      matchesSearch(s, f.search) &&
      matchesVisibility(s, f.visibility) &&
      matchesMembership(s, f.membership) &&
      (!f.hasDocuments || s.document_count > 0),
  )
}

/** Sort a COPY of the list by the given key (name asc is the stable tiebreak). */
export function sortSpaces(spaces: Subject[], sort: SortKey): Subject[] {
  const byName = (a: Subject, b: Subject) =>
    a.name.localeCompare(b.name, undefined, { sensitivity: 'base' })
  const copy = [...spaces]
  switch (sort) {
    case 'documents':
      return copy.sort((a, b) => b.document_count - a.document_count || byName(a, b))
    case 'members':
      return copy.sort((a, b) => b.member_count - a.member_count || byName(a, b))
    case 'newest':
      return copy.sort(
        (a, b) =>
          Date.parse(b.created_at) - Date.parse(a.created_at) || byName(a, b),
      )
    case 'name':
    default:
      return copy.sort(byName)
  }
}

/** Filter then sort — the full client-side pipeline the page renders. */
export function applyFilters(spaces: Subject[], f: SpaceFilterState): Subject[] {
  return sortSpaces(filterSpaces(spaces, f), f.sort)
}

/** The three logical groupings the Library presents, derived from a list. */
export interface SpaceGroups {
  /** Owned & kept private. */
  privateOwned: Subject[]
  /** Owned & published to the community. */
  publicOwned: Subject[]
  /** Public spaces owned by someone else. */
  community: Subject[]
}

export function groupSpaces(spaces: Subject[]): SpaceGroups {
  return {
    privateOwned: spaces.filter((s) => s.is_owner && !s.is_global),
    publicOwned: spaces.filter((s) => s.is_owner && s.is_global),
    community: spaces.filter((s) => !s.is_owner),
  }
}

/** Whether any facet deviates from the defaults (drives the "Clear" control). */
export function hasActiveFilters(f: SpaceFilterState): boolean {
  return (
    f.search.trim() !== '' ||
    f.visibility !== 'all' ||
    f.membership !== 'all' ||
    f.hasDocuments
  )
}
