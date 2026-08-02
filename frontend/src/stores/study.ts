/**
 * Study store
 *
 * Holds the per-subject lists of study guides, quizzes, and flashcard decks
 * (with due counts), keyed by subject id, plus loading/error state. Creation
 * kicks off background generation on the server; the store polls the list until
 * the new artifact reaches a terminal status so the UI reflects progress without
 * a manual refresh.
 *
 * Only lists + generation lifecycle live here — the detail views (a guide's
 * markdown, a quiz attempt, a review session) fetch their own data via
 * `studyApi` and keep local component state, since they're transient.
 *
 * Loading state is deliberately PER LIST (fixes-v5 §05). The three lists used to
 * share one `loading`/`loaded` pair that only flipped once all three had
 * settled, so Guides — the default pane and the cheapest query — was held
 * hostage by Decks, the slowest. Each list now commits the moment its own
 * request lands, and a failed Decks request no longer blanks Guides.
 *
 * `loading` / `loaded` / `error` survive as DERIVED getters because
 * `OverviewTab.vue` (owned by another agent) reads `loaded` to decide whether to
 * render study counts.
 */
import { defineStore } from 'pinia'
import { reactive, ref } from 'vue'
import { studyApi } from '@/api/services'
import { ApiError } from '@/api/client'
import type {
  StudyGuideSummary,
  QuizSummary,
  DeckSummary,
  CreateGuideRequest,
  CreateQuizRequest,
  CreateDeckRequest,
} from '@/types'

/** Per-subject cache of the three artifact lists + their load state. */
export interface SubjectStudy {
  guides: StudyGuideSummary[]
  quizzes: QuizSummary[]
  decks: DeckSummary[]

  /** Per-list in-flight flags — a pane skeletons on its OWN flag, not the max. */
  guidesLoading: boolean
  quizzesLoading: boolean
  decksLoading: boolean
  /** Per-list "has succeeded at least once" — drives stale-while-revalidate. */
  guidesLoaded: boolean
  quizzesLoaded: boolean
  decksLoaded: boolean
  /** Per-list error, rendered inline in that pane with a Retry. */
  guidesError: string
  quizzesError: string
  decksError: string

  /** When `loadAll` last started a fetch; powers the 30s freshness guard. */
  fetchedAt: number | null

  // --- Derived, kept for consumers outside LearnTab ---
  readonly loading: boolean
  readonly loaded: boolean
  readonly error: string
}

/** User-facing list names, used to build the per-list error messages. */
const LIST_LABEL = { guides: 'guides', quizzes: 'quizzes', decks: 'flashcards' } as const

function listError(label: string): string {
  return `Couldn't load ${label}.`
}

function emptyStudy(): SubjectStudy {
  return {
    guides: [],
    quizzes: [],
    decks: [],
    guidesLoading: false,
    quizzesLoading: false,
    decksLoading: false,
    guidesLoaded: false,
    quizzesLoaded: false,
    decksLoaded: false,
    guidesError: '',
    quizzesError: '',
    decksError: '',
    fetchedAt: null,
    get loading(): boolean {
      return this.guidesLoading || this.quizzesLoading || this.decksLoading
    },
    get loaded(): boolean {
      return this.guidesLoaded && this.quizzesLoaded && this.decksLoaded
    },
    get error(): string {
      const failed = [
        this.guidesError && LIST_LABEL.guides,
        this.quizzesError && LIST_LABEL.quizzes,
        this.decksError && LIST_LABEL.decks,
      ].filter(Boolean)
      return failed.length
        ? `Couldn't load ${failed.join(', ')}. Showing what loaded — try refreshing.`
        : ''
    },
  }
}

const EMPTY: SubjectStudy = Object.freeze(emptyStudy())

/** Terminal generation states — polling stops once an artifact reaches one. */
const TERMINAL = new Set(['completed', 'failed'])

/**
 * How long a completed `loadAll` counts as fresh. Short enough that a real
 * change shows up on the next navigation, long enough that hover-prefetch +
 * tab-click + a stray re-render collapse into a single request.
 */
const FRESH_MS = 30_000

export const useStudyStore = defineStore('study', () => {
  const cache = reactive(new Map<number, SubjectStudy>())
  /** Set when a create() hit a 403 (no Gemini key) so the page can warn. */
  const needsKey = ref(false)
  /**
   * Whether `GET /study/overview` exists on this deployment. Flipped off for
   * the rest of the session on the first 404/405 so we stop paying for a
   * doomed round trip before every fallback.
   */
  let overviewSupported = true

  function entry(subjectId: number): SubjectStudy {
    let e = cache.get(subjectId)
    if (!e) {
      e = emptyStudy()
      cache.set(subjectId, e)
    }
    return e
  }

  /** Pure read for render; returns a frozen placeholder until loaded. */
  function studyFor(subjectId: number): SubjectStudy {
    return cache.get(subjectId) ?? EMPTY
  }

  /**
   * Drop the freshness window for a subject so the next `loadAll` really
   * fetches. Called after a create/generation settles; also exposed so a
   * sibling surface (e.g. an upload that changes what can be generated) can
   * invalidate without forcing an immediate request.
   */
  function invalidate(subjectId: number): void {
    const e = cache.get(subjectId)
    if (e) e.fetchedAt = null
  }

  /**
   * Load all three lists for a subject.
   *
   * Prefers `GET /study/overview` (one request, one auth + access check) and
   * degrades to the three individual list endpoints on 404/405 — the deployment
   * may predate that endpoint. Either way each list is committed independently,
   * so the pane that is ready renders while the others are still in flight.
   *
   * Returns immediately if a fetch is already in flight, or if the last one
   * started within `FRESH_MS` — pass `{ force: true }` to override.
   */
  async function loadAll(subjectId: number, opts: { force?: boolean } = {}): Promise<void> {
    const e = entry(subjectId)
    if (!opts.force) {
      if (e.loading) return
      if (e.fetchedAt !== null && Date.now() - e.fetchedAt < FRESH_MS) return
    }
    e.fetchedAt = Date.now()

    if (overviewSupported) {
      e.guidesLoading = true
      e.quizzesLoading = true
      e.decksLoading = true
      e.guidesError = ''
      e.quizzesError = ''
      e.decksError = ''
      try {
        const res = await studyApi.overview(subjectId)
        e.guides = res.guides
        e.quizzes = res.quizzes
        e.decks = res.decks
        e.guidesLoaded = true
        e.quizzesLoaded = true
        e.decksLoaded = true
        return
      } catch (err) {
        if (!isMissingEndpoint(err)) {
          // A real failure (403/500/network) — every list failed together.
          e.guidesError = listError(LIST_LABEL.guides)
          e.quizzesError = listError(LIST_LABEL.quizzes)
          e.decksError = listError(LIST_LABEL.decks)
          return
        }
        overviewSupported = false
      } finally {
        e.guidesLoading = false
        e.quizzesLoading = false
        e.decksLoading = false
      }
    }

    // Fallback: three independent requests, each committing on its own.
    await Promise.all([loadGuides(subjectId), loadQuizzes(subjectId), loadDecks(subjectId)])
  }

  /** A 404/405 means "this build has no /overview", not "this subject failed". */
  function isMissingEndpoint(err: unknown): boolean {
    return err instanceof ApiError && (err.status === 404 || err.status === 405)
  }

  // --- Single-list loads. Also the per-pane Retry handlers: they never throw,
  // they park the failure in that list's own error field. ---
  async function loadGuides(subjectId: number): Promise<void> {
    const e = entry(subjectId)
    e.guidesLoading = true
    e.guidesError = ''
    try {
      e.guides = (await studyApi.listGuides(subjectId)).guides
      e.guidesLoaded = true
    } catch {
      e.guidesError = listError(LIST_LABEL.guides)
    } finally {
      e.guidesLoading = false
    }
  }

  async function loadQuizzes(subjectId: number): Promise<void> {
    const e = entry(subjectId)
    e.quizzesLoading = true
    e.quizzesError = ''
    try {
      e.quizzes = (await studyApi.listQuizzes(subjectId)).quizzes
      e.quizzesLoaded = true
    } catch {
      e.quizzesError = listError(LIST_LABEL.quizzes)
    } finally {
      e.quizzesLoading = false
    }
  }

  async function loadDecks(subjectId: number): Promise<void> {
    const e = entry(subjectId)
    e.decksLoading = true
    e.decksError = ''
    try {
      e.decks = (await studyApi.listDecks(subjectId)).decks
      e.decksLoaded = true
    } catch {
      e.decksError = listError(LIST_LABEL.decks)
    } finally {
      e.decksLoading = false
    }
  }

  // Throwing refreshes, used by the create flows where the caller wants the
  // failure (loadGuides & friends swallow it into per-pane error state).
  async function refreshGuides(subjectId: number): Promise<void> {
    const res = await studyApi.listGuides(subjectId)
    const e = entry(subjectId)
    e.guides = res.guides
    e.guidesLoaded = true
    e.guidesError = ''
  }
  async function refreshQuizzes(subjectId: number): Promise<void> {
    const res = await studyApi.listQuizzes(subjectId)
    const e = entry(subjectId)
    e.quizzes = res.quizzes
    e.quizzesLoaded = true
    e.quizzesError = ''
  }
  async function refreshDecks(subjectId: number): Promise<void> {
    const res = await studyApi.listDecks(subjectId)
    const e = entry(subjectId)
    e.decks = res.decks
    e.decksLoaded = true
    e.decksError = ''
  }

  // =======================================================================
  // Creation + generation polling. Each create inserts a pending artifact on
  // the server, then we poll that list until the artifact is terminal.
  // Returns the created artifact id (or throws; 403 sets needsKey).
  // =======================================================================
  async function createGuide(body: CreateGuideRequest): Promise<number> {
    return withKeyGuard(async () => {
      const created = await studyApi.createGuide(body)
      await refreshGuides(body.subject_id)
      invalidate(body.subject_id)
      pollGuide(body.subject_id, created.id)
      return created.id
    })
  }

  async function createQuiz(body: CreateQuizRequest): Promise<number> {
    return withKeyGuard(async () => {
      const created = await studyApi.createQuiz(body)
      await refreshQuizzes(body.subject_id)
      invalidate(body.subject_id)
      pollQuiz(body.subject_id, created.id)
      return created.id
    })
  }

  async function createDeck(body: CreateDeckRequest): Promise<number> {
    return withKeyGuard(async () => {
      const created = await studyApi.createDeck(body)
      await refreshDecks(body.subject_id)
      invalidate(body.subject_id)
      pollDeck(body.subject_id, created.id)
      return created.id
    })
  }

  /** Run an action, flipping `needsKey` when the server returns 403. */
  async function withKeyGuard<T>(fn: () => Promise<T>): Promise<T> {
    try {
      const result = await fn()
      needsKey.value = false
      return result
    } catch (e) {
      if (e instanceof ApiError && e.status === 403) needsKey.value = true
      throw e
    }
  }

  // --- Polling loops (best-effort; stop on terminal status or after a cap) ---
  const POLL_MS = 2500
  const MAX_POLLS = 80 // ~3.3 min ceiling

  // Every scheduled poll timer, so they can all be cancelled when the study
  // view unmounts or the user switches spaces (mirrors materials.ts). Without
  // this the recursive setTimeout loops keep fetching + mutating the cache
  // after the user has left the page.
  const pollTimers = new Set<ReturnType<typeof setTimeout>>()
  // Bumped by stopPolling; an in-flight tick captured an older generation and
  // will not reschedule (nor apply its result) once it no longer matches.
  let pollGeneration = 0

  function pollGuide(subjectId: number, guideId: number): void {
    poll(async () => {
      const g = await studyApi.getGuide(guideId)
      updateInList(entry(subjectId).guides, g)
      const done = TERMINAL.has(g.status)
      // A finished generation changes the list — don't let the freshness
      // window hide it from the next visit.
      if (done) invalidate(subjectId)
      return done
    })
  }
  function pollQuiz(subjectId: number, quizId: number): void {
    poll(async () => {
      const q = await studyApi.getQuiz(quizId)
      updateInList(entry(subjectId).quizzes, q)
      const done = TERMINAL.has(q.status)
      if (done) invalidate(subjectId)
      return done
    })
  }
  function pollDeck(subjectId: number, deckId: number): void {
    poll(async () => {
      const d = await studyApi.getDeck(deckId)
      updateInList(entry(subjectId).decks, d)
      const done = TERMINAL.has(d.status)
      if (done) invalidate(subjectId)
      return done
    })
  }

  function poll(step: () => Promise<boolean>): void {
    const generation = pollGeneration
    let count = 0
    const schedule = () => {
      const timer = setTimeout(async () => {
        pollTimers.delete(timer)
        if (generation !== pollGeneration) return // cancelled before firing
        count += 1
        let done = true
        try {
          done = await step()
        } catch {
          done = true // stop polling on error; the list still shows last state
        }
        // Cancelled while the step was awaiting: don't reschedule.
        if (generation !== pollGeneration) return
        if (!done && count < MAX_POLLS) schedule()
      }, POLL_MS)
      pollTimers.add(timer)
    }
    schedule()
  }

  /**
   * Cancel every in-flight generation-polling loop. Call on LearnTab unmount
   * and when switching spaces so we stop fetching + mutating the cache for a
   * view the user has left (mirrors `materials.stopAllPolling`).
   */
  function stopPolling(): void {
    pollGeneration += 1
    for (const timer of pollTimers) clearTimeout(timer)
    pollTimers.clear()
  }

  /** Replace (or upsert) an item in a list by id, in place. */
  function updateInList<T extends { id: number }>(list: T[], item: T): void {
    const idx = list.findIndex((x) => x.id === item.id)
    if (idx >= 0) list[idx] = { ...list[idx], ...item }
    else list.unshift(item)
  }

  // --- Deletions (optimistic-ish: call server then drop from the list) ---
  async function deleteGuide(subjectId: number, guideId: number): Promise<void> {
    await studyApi.deleteGuide(guideId)
    const e = entry(subjectId)
    e.guides = e.guides.filter((g) => g.id !== guideId)
  }
  async function deleteQuiz(subjectId: number, quizId: number): Promise<void> {
    await studyApi.deleteQuiz(quizId)
    const e = entry(subjectId)
    e.quizzes = e.quizzes.filter((q) => q.id !== quizId)
  }
  async function deleteDeck(subjectId: number, deckId: number): Promise<void> {
    await studyApi.deleteDeck(deckId)
    const e = entry(subjectId)
    e.decks = e.decks.filter((d) => d.id !== deckId)
  }

  return {
    cache,
    needsKey,
    studyFor,
    loadAll,
    invalidate,
    loadGuides,
    loadQuizzes,
    loadDecks,
    refreshGuides,
    refreshQuizzes,
    refreshDecks,
    createGuide,
    createQuiz,
    createDeck,
    deleteGuide,
    deleteQuiz,
    deleteDeck,
    stopPolling,
  }
})
