import { describe, it, expect, afterEach, beforeEach, vi } from 'vitest'
import { mount, flushPromises, RouterLinkStub, type VueWrapper } from '@vue/test-utils'
import LibraryPage from '../LibraryPage.vue'
import { subjectsApi } from '@/api/services'
import type { DiscoverQuery, PublicSubjectListResponse, Subject } from '@/types'

// The page must never touch the network; stub the whole services module.
vi.mock('@/api/services', () => ({
  subjectsApi: {
    listPublic: vi.fn(),
    subscribe: vi.fn(),
    unsubscribe: vi.fn(),
  },
}))

const toasts = { success: vi.fn(), error: vi.fn(), info: vi.fn(), dismiss: vi.fn() }
vi.mock('@/composables/useToast', () => ({ useToast: () => toasts }))

// Joining navigates (report #8), so the page needs a router. Keep everything
// else real — the page and SpaceRow both import RouterLink from here.
const push = vi.fn()
vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return { ...actual, useRouter: () => ({ push }) }
})

function spaceFixture(over: Partial<Subject> = {}): Subject {
  return {
    id: 1,
    name: 'Linear Algebra',
    slug: 'linear-algebra',
    description: 'Lecture notes and problem sets for MATH 221',
    created_at: '2026-07-01T00:00:00Z',
    last_activity_at: '2026-07-20T00:00:00Z',
    joined_at: null,
    document_count: 24,
    is_global: true,
    is_owner: false,
    member_count: 12,
    owner_username: 'ada',
    owner: null,
    is_subscribed: false,
    members: [],
    relation: 'none',
    ...over,
  }
}

function page(over: Partial<PublicSubjectListResponse> = {}): PublicSubjectListResponse {
  return { subjects: [], total: 0, has_more: false, ...over }
}

/** All params passed to listPublic, in call order. */
function calls(): DiscoverQuery[] {
  return vi.mocked(subjectsApi.listPublic).mock.calls.map((c) => c[0] as DiscoverQuery)
}

function mountPage(): VueWrapper {
  return mount(LibraryPage, {
    global: {
      stubs: {
        RouterLink: RouterLinkStub,
        AppIcon: true,
        MemberStack: true,
        SpaceBadges: true,
        NewSubjectModal: true,
      },
    },
  })
}

/** Type into the filter bar's search box and wait out its 250ms debounce. */
async function search(w: VueWrapper, term: string) {
  const input = w.find('input[type="search"]')
  await input.setValue(term)
  await input.trigger('input')
  vi.advanceTimersByTime(300)
  await flushPromises()
}

beforeEach(() => {
  // Only fake setTimeout: `flushPromises` rides on setImmediate, which must
  // stay real or every `await flushPromises()` below would deadlock.
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  vi.mocked(subjectsApi.listPublic).mockReset()
  vi.mocked(subjectsApi.subscribe).mockReset()
  vi.mocked(subjectsApi.unsubscribe).mockReset()
  toasts.success.mockReset()
  toasts.error.mockReset()
  toasts.info.mockReset()
  push.mockReset()
})

afterEach(() => {
  vi.useRealTimers()
})

describe('LibraryPage (Discover)', () => {
  it('renders the first page and asks for newest-first by default', async () => {
    vi.mocked(subjectsApi.listPublic).mockResolvedValue(
      page({
        subjects: [spaceFixture(), spaceFixture({ id: 2, name: 'Organic Chemistry' })],
        total: 2,
      }),
    )
    const w = mountPage()
    await flushPromises()

    expect(calls()[0]).toEqual({
      sort: 'newest',
      limit: 30,
      offset: 0,
      exclude_mine: true,
    })
    expect(w.findAll('[data-test="discover-list"] > li')).toHaveLength(2)
    expect(w.text()).toContain('Linear Algebra')
    expect(w.text()).toContain('Organic Chemistry')
    expect(w.text()).toContain('showing 2 of 2')
  })

  it('re-queries with q and offset 0 when the search box changes', async () => {
    vi.mocked(subjectsApi.listPublic).mockResolvedValue(
      page({ subjects: [spaceFixture()], total: 1 }),
    )
    const w = mountPage()
    await flushPromises()

    vi.mocked(subjectsApi.listPublic).mockResolvedValue(
      page({ subjects: [spaceFixture({ id: 9, name: 'Algorithms' })], total: 1 }),
    )
    await search(w, 'algo')

    expect(calls().at(-1)).toEqual({
      sort: 'newest',
      limit: 30,
      offset: 0,
      exclude_mine: true,
      q: 'algo',
    })
    expect(w.text()).toContain('Algorithms')
  })

  it('"Load more" requests the next offset and appends without dropping rows', async () => {
    vi.mocked(subjectsApi.listPublic).mockResolvedValue(
      page({ subjects: [spaceFixture()], total: 2, has_more: true }),
    )
    const w = mountPage()
    await flushPromises()

    vi.mocked(subjectsApi.listPublic).mockResolvedValue(
      page({ subjects: [spaceFixture({ id: 2, name: 'Topology' })], total: 2, has_more: false }),
    )
    const more = w.findAll('button').find((b) => b.text().includes('Load more'))
    expect(more).toBeDefined()
    await more!.trigger('click')
    await flushPromises()

    expect(calls().at(-1)).toMatchObject({ offset: 1, limit: 30 })
    expect(w.findAll('[data-test="discover-list"] > li')).toHaveLength(2)
    expect(w.text()).toContain('Topology')
    // No more pages -> the button is gone.
    expect(w.findAll('button').some((b) => b.text().includes('Load more'))).toBe(false)
  })

  it('joining subscribes then navigates to the space (report #8)', async () => {
    vi.mocked(subjectsApi.listPublic).mockResolvedValue(
      page({
        subjects: [spaceFixture(), spaceFixture({ id: 2, name: 'Organic Chemistry' })],
        total: 2,
      }),
    )
    vi.mocked(subjectsApi.subscribe).mockResolvedValue(undefined)
    const w = mountPage()
    await flushPromises()

    const joinBtn = w.findAll('button').find((b) => b.text().includes('Join'))
    expect(joinBtn).toBeDefined()
    await joinBtn!.trigger('click')
    await flushPromises()

    expect(subjectsApi.subscribe).toHaveBeenCalledWith(1)
    // The NAMED route with params, so the owner handle and slug get encoded.
    expect(push).toHaveBeenCalledWith({
      name: 'space',
      params: { owner: 'ada', subjectSlug: 'linear-algebra' },
    })
    expect(toasts.success).toHaveBeenCalledWith('Joined “Linear Algebra”')
    // No refetch, and no Undo strip to be dismissed.
    expect(calls()).toHaveLength(1)
  })

  it('falls back to Home (never /library) when the owner has no handle', async () => {
    vi.mocked(subjectsApi.listPublic).mockResolvedValue(
      page({ subjects: [spaceFixture({ owner_username: null })], total: 1 }),
    )
    vi.mocked(subjectsApi.subscribe).mockResolvedValue(undefined)
    const w = mountPage()
    await flushPromises()

    await w
      .findAll('button')
      .find((b) => b.text().includes('Join'))!
      .trigger('click')
    await flushPromises()

    // Discover hides joined spaces (`exclude_mine`), so /library would be a
    // dead end; Home actually lists what the user just joined.
    expect(push).toHaveBeenCalledWith({ name: 'home' })
  })

  it('no longer renders an Undo strip after joining', async () => {
    vi.mocked(subjectsApi.listPublic).mockResolvedValue(
      page({ subjects: [spaceFixture()], total: 1 }),
    )
    vi.mocked(subjectsApi.subscribe).mockResolvedValue(undefined)
    const w = mountPage()
    await flushPromises()

    await w
      .findAll('button')
      .find((b) => b.text().includes('Join'))!
      .trigger('click')
    await flushPromises()

    expect(w.findAll('button').some((b) => b.text().includes('Undo'))).toBe(false)
    expect(w.text()).not.toContain('Undo')
    // The 10s timer is gone too: advancing time changes nothing.
    vi.advanceTimersByTime(15000)
    await flushPromises()
    expect(w.text()).not.toContain('Undo')
    expect(subjectsApi.unsubscribe).not.toHaveBeenCalled()
  })

  it('drops the row and toasts the reason when the API rejects the join with 400', async () => {
    const { ApiError } = await import('@/api/client')
    vi.mocked(subjectsApi.listPublic).mockResolvedValue(
      page({ subjects: [spaceFixture()], total: 1 }),
    )
    vi.mocked(subjectsApi.subscribe).mockRejectedValue(new ApiError('Subject is not global', 400))
    const w = mountPage()
    await flushPromises()

    await w
      .findAll('button')
      .find((b) => b.text().includes('Join'))!
      .trigger('click')
    await flushPromises()

    expect(toasts.error).toHaveBeenCalledWith('Subject is not global')
    expect(w.findAll('[data-test="discover-list"] > li')).toHaveLength(0)
  })

  it('shows the all-joined state when the catalogue is empty but public spaces exist', async () => {
    vi.mocked(subjectsApi.listPublic)
      // Page 0 with exclude_mine -> nothing left to discover.
      .mockResolvedValueOnce(page({ subjects: [], total: 0 }))
      // Probe without exclude_mine -> the community is not actually empty.
      .mockResolvedValueOnce(page({ subjects: [], total: 7 }))
    const w = mountPage()
    await flushPromises()

    expect(calls()[1]).toEqual({ limit: 1, offset: 0, exclude_mine: false })
    expect(w.text()).toContain("You're in every public space")
  })

  it('invites the user to publish when no public space exists at all', async () => {
    vi.mocked(subjectsApi.listPublic).mockResolvedValue(page({ subjects: [], total: 0 }))
    const w = mountPage()
    await flushPromises()

    expect(w.text()).toContain('Nothing to discover yet')
  })

  it('offers Clear search when a query matches nothing', async () => {
    vi.mocked(subjectsApi.listPublic).mockResolvedValue(
      page({ subjects: [spaceFixture()], total: 1 }),
    )
    const w = mountPage()
    await flushPromises()

    vi.mocked(subjectsApi.listPublic).mockResolvedValue(page({ subjects: [], total: 0 }))
    await search(w, 'zzz')

    expect(w.text()).toContain('No public spaces match “zzz”')
    // The empty-for-query branch must NOT fire the "is the community empty?" probe.
    expect(calls().every((c) => c.exclude_mine !== false)).toBe(true)
  })
})
