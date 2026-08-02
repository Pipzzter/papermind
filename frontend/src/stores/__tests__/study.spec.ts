import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import type { StudyGuideSummary, QuizSummary, DeckSummary } from '@/types'

// Mock the API layer the store depends on. `@/api/client` is NOT mocked: the
// store only imports `ApiError` from it (it branches on `instanceof`), and every
// request — `/study/overview` included — now goes through a `studyApi` wrapper.
const h = vi.hoisted(() => ({
  overview: vi.fn(),
  listGuides: vi.fn(),
  listQuizzes: vi.fn(),
  listDecks: vi.fn(),
}))

vi.mock('@/api/services', () => ({
  studyApi: {
    overview: h.overview,
    listGuides: h.listGuides,
    listQuizzes: h.listQuizzes,
    listDecks: h.listDecks,
    createGuide: vi.fn(),
    createQuiz: vi.fn(),
    createDeck: vi.fn(),
    getGuide: vi.fn(),
    getQuiz: vi.fn(),
    getDeck: vi.fn(),
    deleteGuide: vi.fn(),
    deleteQuiz: vi.fn(),
    deleteDeck: vi.fn(),
  },
}))

import { ApiError } from '@/api/client'
import { useStudyStore } from '../study'

const GUIDES = [{ id: 1, title: 'G', status: 'completed' }] as unknown as StudyGuideSummary[]
const QUIZZES = [{ id: 2, title: 'Q', status: 'completed' }] as unknown as QuizSummary[]
const DECKS = [{ id: 3, title: 'D', status: 'completed' }] as unknown as DeckSummary[]

/** Make `/overview` unavailable so the three-request fallback path is used. */
function overviewMissing() {
  h.overview.mockRejectedValue(new ApiError('Not Found', 404))
}

/** A promise plus its resolve/reject, for deliberately hanging a request. */
function deferred<T>() {
  let resolve!: (v: T) => void
  let reject!: (e: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.clearAllMocks()
  h.overview.mockResolvedValue({ guides: GUIDES, quizzes: QUIZZES, decks: DECKS })
  h.listGuides.mockResolvedValue({ guides: GUIDES })
  h.listQuizzes.mockResolvedValue({ quizzes: QUIZZES })
  h.listDecks.mockResolvedValue({ decks: DECKS })
})

afterEach(() => {
  vi.useRealTimers()
})

describe('study store — loadAll via /study/overview', () => {
  it('uses the single overview request and skips the three list calls', async () => {
    const store = useStudyStore()
    await store.loadAll(7)

    expect(h.overview).toHaveBeenCalledTimes(1)
    expect(h.overview).toHaveBeenCalledWith(7)
    expect(h.listGuides).not.toHaveBeenCalled()
    expect(h.listQuizzes).not.toHaveBeenCalled()
    expect(h.listDecks).not.toHaveBeenCalled()

    const e = store.studyFor(7)
    expect(e.guides).toEqual(GUIDES)
    expect(e.quizzes).toEqual(QUIZZES)
    expect(e.decks).toEqual(DECKS)
    expect(e.loaded).toBe(true)
    expect(e.loading).toBe(false)
  })

  it('falls back to the three individual calls when /overview 404s', async () => {
    overviewMissing()
    const store = useStudyStore()
    await store.loadAll(7)

    expect(h.listGuides).toHaveBeenCalledWith(7)
    expect(h.listQuizzes).toHaveBeenCalledWith(7)
    expect(h.listDecks).toHaveBeenCalledWith(7)

    const e = store.studyFor(7)
    expect(e.guides).toEqual(GUIDES)
    expect(e.quizzes).toEqual(QUIZZES)
    expect(e.decks).toEqual(DECKS)
    expect(e.loaded).toBe(true)
  })

  it('remembers that /overview is missing and stops asking for it', async () => {
    overviewMissing()
    const store = useStudyStore()
    await store.loadAll(7)
    await store.loadAll(8)

    expect(h.overview).toHaveBeenCalledTimes(1)
    expect(h.listGuides).toHaveBeenCalledTimes(2)
  })

  it('treats a non-404 overview failure as a real failure, not a missing endpoint', async () => {
    h.overview.mockRejectedValue(new ApiError('Boom', 500))
    const store = useStudyStore()
    await store.loadAll(7)

    expect(h.listGuides).not.toHaveBeenCalled()
    const e = store.studyFor(7)
    expect(e.guidesError).toBeTruthy()
    expect(e.decksError).toBeTruthy()
    expect(e.loading).toBe(false)
  })
})

describe('study store — per-list loading (the headline fix)', () => {
  it('commits Guides while Decks is still in flight', async () => {
    overviewMissing()
    const decks = deferred<{ decks: DeckSummary[] }>()
    h.listDecks.mockReturnValue(decks.promise)

    const store = useStudyStore()
    const done = store.loadAll(7)
    // Let the overview rejection + the two fast list calls settle.
    await vi.waitFor(() => expect(store.studyFor(7).guidesLoaded).toBe(true))

    const e = store.studyFor(7)
    // Guides is renderable…
    expect(e.guides).toEqual(GUIDES)
    expect(e.guidesLoading).toBe(false)
    expect(e.quizzesLoaded).toBe(true)
    // …while Decks still shows its own skeleton.
    expect(e.decksLoaded).toBe(false)
    expect(e.decksLoading).toBe(true)
    // The aggregate getters agree: something is still loading.
    expect(e.loading).toBe(true)
    expect(e.loaded).toBe(false)

    decks.resolve({ decks: DECKS })
    await done
    expect(store.studyFor(7).decksLoaded).toBe(true)
  })

  it('keeps a failed Decks request out of Guides and Quizzes', async () => {
    overviewMissing()
    h.listDecks.mockRejectedValue(new ApiError('Boom', 500))

    const store = useStudyStore()
    await store.loadAll(7)

    const e = store.studyFor(7)
    expect(e.guides).toEqual(GUIDES)
    expect(e.quizzes).toEqual(QUIZZES)
    expect(e.guidesError).toBe('')
    expect(e.quizzesError).toBe('')
    expect(e.decksError).toContain('flashcards')
    expect(e.decks).toEqual([])
  })

  it('retries just one list without touching the others', async () => {
    overviewMissing()
    h.listDecks.mockRejectedValueOnce(new ApiError('Boom', 500))

    const store = useStudyStore()
    await store.loadAll(7)
    expect(store.studyFor(7).decksError).toBeTruthy()

    await store.loadDecks(7)

    const e = store.studyFor(7)
    expect(e.decksError).toBe('')
    expect(e.decks).toEqual(DECKS)
    expect(h.listGuides).toHaveBeenCalledTimes(1)
  })
})

describe('study store — freshness guard', () => {
  it('makes no network call inside the 30s window, and one with { force: true }', async () => {
    const store = useStudyStore()
    await store.loadAll(7)
    expect(h.overview).toHaveBeenCalledTimes(1)

    await store.loadAll(7)
    expect(h.overview).toHaveBeenCalledTimes(1)

    await store.loadAll(7, { force: true })
    expect(h.overview).toHaveBeenCalledTimes(2)
  })

  it('refetches once the window has elapsed', async () => {
    const store = useStudyStore()
    const now = Date.now()
    const clock = vi.spyOn(Date, 'now')
    clock.mockReturnValue(now)
    await store.loadAll(7)

    clock.mockReturnValue(now + 31_000)
    await store.loadAll(7)
    expect(h.overview).toHaveBeenCalledTimes(2)
    clock.mockRestore()
  })

  it('collapses a hover prefetch and the tab click into one request', async () => {
    const overview = deferred<{
      guides: StudyGuideSummary[]
      quizzes: QuizSummary[]
      decks: DeckSummary[]
    }>()
    h.overview.mockReturnValue(overview.promise)

    const store = useStudyStore()
    const prefetch = store.loadAll(7) // hover
    const onClick = store.loadAll(7) // the click that follows
    expect(h.overview).toHaveBeenCalledTimes(1)

    overview.resolve({ guides: GUIDES, quizzes: QUIZZES, decks: DECKS })
    await Promise.all([prefetch, onClick])
    expect(store.studyFor(7).loaded).toBe(true)
  })

  it('is per subject — a different space is not considered fresh', async () => {
    const store = useStudyStore()
    await store.loadAll(7)
    await store.loadAll(9)
    expect(h.overview).toHaveBeenCalledTimes(2)
    expect(h.overview).toHaveBeenLastCalledWith(9)
  })
})

describe('study store — invalidate', () => {
  it('drops the freshness window so the next load really fetches', async () => {
    const store = useStudyStore()
    await store.loadAll(7)
    expect(h.overview).toHaveBeenCalledTimes(1)

    store.invalidate(7)
    await store.loadAll(7)
    expect(h.overview).toHaveBeenCalledTimes(2)
  })
})
