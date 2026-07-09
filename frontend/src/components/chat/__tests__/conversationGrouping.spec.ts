import { describe, it, expect } from 'vitest'
import { groupByRecency, parseTimestamp } from '../conversationGrouping'
import type { ConversationSummary } from '@/types'

function conv(id: number, updated_at: string): ConversationSummary {
  return {
    id,
    subject_id: 1,
    subject_name: 'Space',
    title: `c${id}`,
    created_at: updated_at,
    updated_at,
  }
}

// Fixed reference "now": 2026-07-09 12:00 local.
const NOW = new Date(2026, 6, 9, 12, 0, 0).getTime()

describe('groupByRecency', () => {
  it('buckets Today / Previous 7 days / Older by updated_at', () => {
    const todayMorning = new Date(2026, 6, 9, 8, 30, 0).toISOString()
    const threeDaysAgo = new Date(2026, 6, 6, 9, 0, 0).toISOString()
    const lastMonth = new Date(2026, 5, 1, 9, 0, 0).toISOString()

    const groups = groupByRecency(
      [conv(1, todayMorning), conv(2, threeDaysAgo), conv(3, lastMonth)],
      NOW,
    )

    expect(groups.map((g) => g.key)).toEqual(['today', 'previous7', 'older'])
    expect(groups[0].items.map((c) => c.id)).toEqual([1])
    expect(groups[1].items.map((c) => c.id)).toEqual([2])
    expect(groups[2].items.map((c) => c.id)).toEqual([3])
  })

  it('preserves input order within a bucket (newest-first from the API)', () => {
    const a = new Date(2026, 6, 9, 11, 0, 0).toISOString()
    const b = new Date(2026, 6, 9, 9, 0, 0).toISOString()
    const groups = groupByRecency([conv(10, a), conv(11, b)], NOW)
    expect(groups).toHaveLength(1)
    expect(groups[0].items.map((c) => c.id)).toEqual([10, 11])
  })

  it('omits empty groups', () => {
    const lastMonth = new Date(2026, 5, 1).toISOString()
    const groups = groupByRecency([conv(1, lastMonth)], NOW)
    expect(groups.map((g) => g.key)).toEqual(['older'])
  })

  it('treats the exact start-of-today boundary as Today', () => {
    const startOfToday = new Date(2026, 6, 9, 0, 0, 0).toISOString()
    const groups = groupByRecency([conv(1, startOfToday)], NOW)
    expect(groups[0].key).toBe('today')
  })

  it('puts unparseable timestamps in Older', () => {
    const groups = groupByRecency([conv(1, 'not-a-date')], NOW)
    expect(groups).toHaveLength(1)
    expect(groups[0].key).toBe('older')
  })

  it('parses Postgres "space" timestamps as well as ISO', () => {
    expect(parseTimestamp('2026-07-09T12:00:00+00:00')).toBe(
      parseTimestamp('2026-07-09 12:00:00+00:00'),
    )
  })
})
