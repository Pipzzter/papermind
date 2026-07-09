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
interface SubjectStudy {
  guides: StudyGuideSummary[]
  quizzes: QuizSummary[]
  decks: DeckSummary[]
  loading: boolean
  loaded: boolean
  error: string
}

function emptyStudy(): SubjectStudy {
  return {
    guides: [],
    quizzes: [],
    decks: [],
    loading: false,
    loaded: false,
    error: '',
  }
}

const EMPTY: SubjectStudy = Object.freeze(emptyStudy())

/** Terminal generation states — polling stops once an artifact reaches one. */
const TERMINAL = new Set(['completed', 'failed'])

export const useStudyStore = defineStore('study', () => {
  const cache = reactive(new Map<number, SubjectStudy>())
  /** Set when a create() hit a 403 (no Gemini key) so the page can warn. */
  const needsKey = ref(false)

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

  /** Load (or reload) all three lists for a subject in parallel. */
  async function loadAll(subjectId: number): Promise<void> {
    const e = entry(subjectId)
    e.loading = true
    e.error = ''
    const [guides, quizzes, decks] = await Promise.allSettled([
      studyApi.listGuides(subjectId),
      studyApi.listQuizzes(subjectId),
      studyApi.listDecks(subjectId),
    ])
    const failed: string[] = []
    if (guides.status === 'fulfilled') e.guides = guides.value.guides
    else failed.push('guides')
    if (quizzes.status === 'fulfilled') e.quizzes = quizzes.value.quizzes
    else failed.push('quizzes')
    if (decks.status === 'fulfilled') e.decks = decks.value.decks
    else failed.push('flashcards')

    e.error = failed.length
      ? `Couldn't load ${failed.join(', ')}. Showing what loaded — try refreshing.`
      : ''
    e.loaded = true
    e.loading = false
  }

  async function refreshGuides(subjectId: number): Promise<void> {
    const res = await studyApi.listGuides(subjectId)
    entry(subjectId).guides = res.guides
  }
  async function refreshQuizzes(subjectId: number): Promise<void> {
    const res = await studyApi.listQuizzes(subjectId)
    entry(subjectId).quizzes = res.quizzes
  }
  async function refreshDecks(subjectId: number): Promise<void> {
    const res = await studyApi.listDecks(subjectId)
    entry(subjectId).decks = res.decks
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
      pollGuide(body.subject_id, created.id)
      return created.id
    })
  }

  async function createQuiz(body: CreateQuizRequest): Promise<number> {
    return withKeyGuard(async () => {
      const created = await studyApi.createQuiz(body)
      await refreshQuizzes(body.subject_id)
      pollQuiz(body.subject_id, created.id)
      return created.id
    })
  }

  async function createDeck(body: CreateDeckRequest): Promise<number> {
    return withKeyGuard(async () => {
      const created = await studyApi.createDeck(body)
      await refreshDecks(body.subject_id)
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
      return TERMINAL.has(g.status)
    })
  }
  function pollQuiz(subjectId: number, quizId: number): void {
    poll(async () => {
      const q = await studyApi.getQuiz(quizId)
      updateInList(entry(subjectId).quizzes, q)
      return TERMINAL.has(q.status)
    })
  }
  function pollDeck(subjectId: number, deckId: number): void {
    poll(async () => {
      const d = await studyApi.getDeck(deckId)
      updateInList(entry(subjectId).decks, d)
      return TERMINAL.has(d.status)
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
   * Cancel every in-flight generation-polling loop. Call on StudyPage/tab
   * unmount and when switching spaces so we stop fetching + mutating the cache
   * for a view the user has left (mirrors `materials.stopAllPolling`).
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
