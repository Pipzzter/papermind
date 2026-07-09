import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises, RouterLinkStub } from '@vue/test-utils'
import ActivityTab from '../ActivityTab.vue'
import type { ActivityEventInfo } from '@/types'

const h = vi.hoisted(() => ({ activity: vi.fn() }))

vi.mock('@/api/services', () => ({
  subjectsApi: { activity: h.activity },
}))

function eventObj(over: Partial<ActivityEventInfo> = {}): ActivityEventInfo {
  return {
    id: 1,
    event_type: 'document_uploaded',
    actor: { id: 2, username: 'ana', full_name: 'Ana Ng', avatar_url: null },
    payload: { filename: 'lecture-3.pdf' },
    created_at: new Date().toISOString(),
    ...over,
  }
}

function mountTab(props: { subjectId: number; canView: boolean }) {
  return mount(ActivityTab, {
    props,
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
}

beforeEach(() => {
  h.activity.mockReset()
})

describe('ActivityTab membership gating', () => {
  it('community non-member sees the lock hint and never fetches the feed', async () => {
    const w = mountTab({ subjectId: 7, canView: false })
    await flushPromises()

    expect(w.text()).toContain('Members only')
    expect(w.text()).toContain('Join this space')
    expect(h.activity).not.toHaveBeenCalled()
  })

  it('owner/member sees rendered activity sentences with the actor', async () => {
    h.activity.mockResolvedValue([eventObj()])
    const w = mountTab({ subjectId: 7, canView: true })
    await flushPromises()

    expect(h.activity).toHaveBeenCalledWith(7)
    // Actor chip + formatActivity predicate ("added \"lecture-3.pdf\"").
    expect(w.text()).toContain('Ana Ng')
    expect(w.text()).toContain('added')
    expect(w.text()).toContain('lecture-3.pdf')
    expect(w.text()).not.toContain('Members only')
  })

  it('renders the empty state when a member has no activity yet', async () => {
    h.activity.mockResolvedValue([])
    const w = mountTab({ subjectId: 7, canView: true })
    await flushPromises()

    expect(w.text()).toContain('No activity yet')
  })

  it('falls back to the lock hint when the feed 403s despite canView', async () => {
    const { ApiError } = await import('@/api/client')
    h.activity.mockRejectedValue(new ApiError('Join this space to see its activity', 403))
    const w = mountTab({ subjectId: 7, canView: true })
    await flushPromises()

    expect(w.text()).toContain('Members only')
  })
})
