/**
 * Recency grouping for the global conversation sidebar (Session 4 / DECISIONS D6).
 *
 * Buckets the caller's conversations into "Today" / "Previous 7 days" / "Older"
 * by their derived `updated_at` (latest activity). Kept as a pure function
 * (separate from the .vue component) so the bucket boundaries are unit-testable
 * without mounting anything. Input order is PRESERVED within each bucket — the
 * backend already returns rows newest-first — so callers get a stable,
 * newest-first list per group.
 */
import type { ConversationSummary } from '@/types'

export type RecencyKey = 'today' | 'previous7' | 'older'

export interface RecencyGroup {
  key: RecencyKey
  label: string
  items: ConversationSummary[]
}

/** Parse a backend timestamp (ISO, or Postgres `str(datetime)` with a space). */
export function parseTimestamp(value: string): number {
  // Normalise a space separator to 'T' so both "2026-07-09 12:00:00+00:00" and
  // ISO "2026-07-09T12:00:00Z" parse consistently across engines.
  const t = Date.parse(value.replace(' ', 'T'))
  return Number.isNaN(t) ? Date.parse(value) : t
}

/**
 * Group conversations by recency relative to `now` (defaults to the current
 * time). "Today" = on or after local midnight; "Previous 7 days" = within the
 * seven days before that; everything else (and anything with an unparseable
 * timestamp) is "Older". Empty groups are omitted.
 */
export function groupByRecency(
  conversations: readonly ConversationSummary[],
  now: number = Date.now(),
): RecencyGroup[] {
  const ref = new Date(now)
  const startOfToday = new Date(
    ref.getFullYear(),
    ref.getMonth(),
    ref.getDate(),
  ).getTime()
  const startOfWindow = startOfToday - 7 * 24 * 60 * 60 * 1000

  const today: ConversationSummary[] = []
  const previous7: ConversationSummary[] = []
  const older: ConversationSummary[] = []

  for (const c of conversations) {
    const t = parseTimestamp(c.updated_at)
    if (Number.isNaN(t) || t < startOfWindow) {
      older.push(c)
    } else if (t >= startOfToday) {
      today.push(c)
    } else {
      previous7.push(c)
    }
  }

  const groups: RecencyGroup[] = []
  if (today.length) groups.push({ key: 'today', label: 'Today', items: today })
  if (previous7.length)
    groups.push({ key: 'previous7', label: 'Previous 7 days', items: previous7 })
  if (older.length) groups.push({ key: 'older', label: 'Older', items: older })
  return groups
}
