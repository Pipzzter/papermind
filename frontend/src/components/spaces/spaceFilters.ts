/**
 * Pure filter/sort state for the shared space lists (refactor v4, plan 03 §6).
 *
 * Home ("mine") and Discover ("discover") render the SAME filter bar over
 * DIFFERENT sort vocabularies and facets, and both hand the result straight to
 * the server (ORCHESTRATOR C4 — filtering/sorting is server-side now, there is
 * no client-side pipeline any more). Keeping the state shape + the query
 * translation here, framework-free, means both pages agree and the logic is
 * unit-testable without mounting anything.
 *
 * Terminology: the data type stays `Subject`; every user-visible string says
 * "Space" (ORCHESTRATOR C7).
 */
import type { DiscoverQuery, DiscoverSort, MySpaceSort, MySpacesQuery } from '@/types'

/** Which list a filter bar drives. */
export type SpaceFilterMode = 'mine' | 'discover'

/** Sort options offered on Home (`GET /subjects/`), in menu order. */
export const MY_SPACE_SORTS: { value: MySpaceSort; label: string }[] = [
  { value: 'recent', label: 'Recently active' },
  { value: 'joined', label: 'Recently joined' },
  { value: 'newest', label: 'Newest' },
  { value: 'name', label: 'Name (A–Z)' },
]

/** Sort options offered on Discover (`GET /subjects/public`), in menu order. */
export const DISCOVER_SORTS: { value: DiscoverSort; label: string }[] = [
  { value: 'newest', label: 'Newest' },
  { value: 'active', label: 'Recently active' },
  { value: 'members', label: 'Most members' },
  { value: 'documents', label: 'Most materials' },
  { value: 'name', label: 'Name (A–Z)' },
]

/**
 * The whole filter bar's state. `sort` is a plain string because the two modes
 * use different enums; `toQuery` narrows it back per mode. `visibility` and
 * `relation` are only meaningful in `mine` mode (Discover is public-only and
 * excludes spaces you are already in) but are carried in both so one v-model
 * type serves both pages.
 */
export interface SpaceFilterState {
  q: string
  sort: string
  visibility: 'all' | 'public' | 'private'
  relation: 'all' | 'owner' | 'member'
}

/** The default sort per mode — also the server default, so it sends no param. */
const DEFAULT_SORT: Record<SpaceFilterMode, string> = {
  mine: 'recent',
  discover: 'newest',
}

/** A pristine state for `mode`: empty search, default sort, all facets open. */
export function defaultFilters(mode: SpaceFilterMode): SpaceFilterState {
  return {
    q: '',
    sort: DEFAULT_SORT[mode],
    visibility: 'all',
    relation: 'all',
  }
}

/**
 * Whether anything deviates from `defaultFilters(mode)` — drives the "Clear"
 * button. In `discover` mode the visibility/relation facets are not rendered,
 * so they never count as active there even if a stale value is carried over.
 */
export function hasActiveFilters(s: SpaceFilterState, mode: SpaceFilterMode): boolean {
  if (s.q.trim() !== '') return true
  if (s.sort !== DEFAULT_SORT[mode]) return true
  if (mode === 'mine' && (s.visibility !== 'all' || s.relation !== 'all')) return true
  return false
}

/** Narrow an arbitrary string to a known sort, falling back to the default. */
function sortFor<T extends string>(value: string, allowed: readonly T[], fallback: T): T {
  return (allowed as readonly string[]).includes(value) ? (value as T) : fallback
}

/**
 * Translate the state into the params for the matching endpoint. Anything at
 * its default (empty search, `all` facet, default sort) is OMITTED so the
 * request stays as short as the legacy one and the server's own defaults apply.
 */
export function toQuery(s: SpaceFilterState, mode: SpaceFilterMode): MySpacesQuery | DiscoverQuery {
  const q = s.q.trim()
  if (mode === 'discover') {
    const out: DiscoverQuery = {}
    if (q) out.q = q
    const sort = sortFor(
      s.sort,
      DISCOVER_SORTS.map((o) => o.value),
      'newest',
    )
    if (sort !== 'newest') out.sort = sort
    return out
  }

  const out: MySpacesQuery = {}
  if (q) out.q = q
  const sort = sortFor(
    s.sort,
    MY_SPACE_SORTS.map((o) => o.value),
    'recent',
  )
  if (sort !== 'recent') out.sort = sort
  if (s.visibility !== 'all') out.visibility = s.visibility
  if (s.relation !== 'all') out.relation = s.relation
  return out
}
