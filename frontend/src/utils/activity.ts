/**
 * Activity-feed rendering helpers (CONTRACTS C5).
 *
 * `formatActivity` turns an `ActivityEventInfo` into a human sentence PREDICATE
 * — the part that follows the actor, e.g. "added **lecture-3.pdf**". The feed UI
 * (Session 4) renders the actor separately (avatar chip + name), then this
 * predicate, matching the C5 pattern "**{actor}** added **{filename}**".
 *
 * Unknown event types return "did something" so the feed is forward-compatible
 * with new event types the backend may add.
 */
import type { ActivityEventInfo, UserRef } from '@/types'

/** Best display name for a UserRef-shaped payload value (full_name → @username → fallback). */
function refName(ref: unknown, fallback = 'someone'): string {
  if (ref && typeof ref === 'object') {
    const u = ref as Partial<UserRef>
    if (u.full_name) return u.full_name
    if (u.username) return `@${u.username}`
  }
  return fallback
}

/** Read a string payload key defensively (payload is an open Record). */
function str(payload: Record<string, unknown>, key: string): string {
  const v = payload[key]
  return typeof v === 'string' ? v : ''
}

/**
 * The predicate sentence for an event (no actor prefix). Examples:
 * - document_uploaded → `added "notes.pdf"`
 * - member_joined (via added) → `added Ada Lovelace`
 * - space_renamed → `renamed the space from "A" to "B"`
 */
export function formatActivity(event: ActivityEventInfo): string {
  const p = event.payload ?? {}
  switch (event.event_type) {
    case 'space_created':
      return 'created this space'
    case 'space_renamed': {
      const from = str(p, 'from')
      const to = str(p, 'to')
      if (from && to) return `renamed the space from “${from}” to “${to}”`
      return 'renamed this space'
    }
    case 'space_published':
      return 'made this space public'
    case 'space_unpublished':
      return 'made this space private'
    case 'document_uploaded':
      return `added “${str(p, 'filename') || 'a document'}”`
    case 'document_deleted':
      return `removed “${str(p, 'filename') || 'a document'}”`
    case 'member_joined': {
      const via = str(p, 'via')
      if (via === 'invite') return 'joined via invite'
      if (via === 'added') return `added ${refName(p.user)}`
      // 'subscribe' (or unknown via): the actor joined themselves.
      return 'joined this space'
    }
    case 'member_removed':
      return `removed ${refName(p.user, 'a member')}`
    case 'member_left':
      return 'left this space'
    default:
      return 'did something'
  }
}
