import { describe, it, expect } from 'vitest'
import { formatActivity } from '../activity'
import type { ActivityEventInfo } from '@/types'

function ev(
  event_type: string,
  payload: Record<string, unknown> = {},
): ActivityEventInfo {
  return { id: 1, event_type, actor: null, payload, created_at: '2026-01-01T00:00:00Z' }
}

describe('formatActivity', () => {
  it('renders document events with the filename', () => {
    expect(formatActivity(ev('document_uploaded', { filename: 'notes.pdf' }))).toBe(
      'added “notes.pdf”',
    )
    expect(formatActivity(ev('document_deleted', { filename: 'old.pdf' }))).toBe(
      'removed “old.pdf”',
    )
  })

  it('renders space lifecycle events', () => {
    expect(formatActivity(ev('space_created'))).toBe('created this space')
    expect(formatActivity(ev('space_published'))).toBe('made this space public')
    expect(formatActivity(ev('space_unpublished'))).toBe('made this space private')
    expect(formatActivity(ev('space_renamed', { from: 'A', to: 'B' }))).toBe(
      'renamed the space from “A” to “B”',
    )
  })

  it('distinguishes member_joined by "via"', () => {
    expect(formatActivity(ev('member_joined', { via: 'invite' }))).toBe('joined via invite')
    expect(formatActivity(ev('member_joined', { via: 'subscribe' }))).toBe(
      'joined this space',
    )
    expect(
      formatActivity(
        ev('member_joined', { via: 'added', user: { full_name: 'Ada Lovelace' } }),
      ),
    ).toBe('added Ada Lovelace')
  })

  it('uses @username when a member payload has no full_name', () => {
    expect(
      formatActivity(ev('member_removed', { user: { username: 'grace' } })),
    ).toBe('removed @grace')
  })

  it('renders member_left', () => {
    expect(formatActivity(ev('member_left'))).toBe('left this space')
  })

  it('falls back to "did something" for unknown types (forward-compatible)', () => {
    expect(formatActivity(ev('future_event_type'))).toBe('did something')
  })
})
