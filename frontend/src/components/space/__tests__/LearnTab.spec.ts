import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises, RouterLinkStub } from '@vue/test-utils'
import LearnTab from '../LearnTab.vue'

/** A study-store entry with per-list flags; overrides win. */
function entry(overrides: Record<string, unknown> = {}) {
  const e = {
    guides: [] as unknown[],
    quizzes: [] as unknown[],
    decks: [] as unknown[],
    guidesLoading: false,
    quizzesLoading: false,
    decksLoading: false,
    guidesLoaded: true,
    quizzesLoaded: true,
    decksLoaded: true,
    guidesError: '',
    quizzesError: '',
    decksError: '',
    fetchedAt: 0,
    ...overrides,
  }
  return {
    ...e,
    get loading() {
      return e.guidesLoading || e.quizzesLoading || e.decksLoading
    },
    get loaded() {
      return e.guidesLoaded && e.quizzesLoaded && e.decksLoaded
    },
    get error() {
      return e.guidesError || e.quizzesError || e.decksError
    },
  }
}

const h = vi.hoisted(() => ({
  hasAnyAiKey: true,
  loadAll: vi.fn(),
  loadGuides: vi.fn(),
  loadQuizzes: vi.fn(),
  loadDecks: vi.fn(),
  stopPolling: vi.fn(),
  entry: {} as Record<string, unknown>,
}))

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    get hasAnyAiKey() {
      return h.hasAnyAiKey
    },
  }),
}))

vi.mock('@/stores/study', () => ({
  useStudyStore: () => ({
    studyFor: () => h.entry,
    loadAll: h.loadAll,
    loadGuides: h.loadGuides,
    loadQuizzes: h.loadQuizzes,
    loadDecks: h.loadDecks,
    stopPolling: h.stopPolling,
  }),
}))

// Stub the three heavy panes; we only care that Learn hosts and feeds them.
vi.mock('@/components/study/GuidesTab.vue', () => ({
  default: {
    name: 'GuidesTab',
    props: ['subjectId', 'defaultDocumentId', 'defaultFolderId'],
    template: '<div class="GuidesTab" />',
  },
}))
vi.mock('@/components/study/QuizzesTab.vue', () => ({
  default: {
    name: 'QuizzesTab',
    props: ['subjectId', 'defaultDocumentId', 'defaultFolderId'],
    template: '<div class="QuizzesTab" />',
  },
}))
vi.mock('@/components/study/FlashcardsTab.vue', () => ({
  default: {
    name: 'FlashcardsTab',
    props: ['subjectId', 'defaultDocumentId', 'defaultFolderId'],
    template: '<div class="FlashcardsTab" />',
  },
}))

function mountLearn(props: Record<string, unknown> = {}) {
  return mount(LearnTab, {
    props: { subjectId: 7, ...props },
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
}

/** Click one of the three sub-tabs by label. */
async function openPane(w: ReturnType<typeof mountLearn>, label: string) {
  await w
    .findAll('[role="tab"]')
    .find((b) => b.text() === label)
    ?.trigger('click')
  await flushPromises()
}

beforeEach(() => {
  h.hasAnyAiKey = true
  h.entry = entry()
  h.loadAll.mockReset().mockResolvedValue(undefined)
  h.loadGuides.mockReset().mockResolvedValue(undefined)
  h.loadQuizzes.mockReset().mockResolvedValue(undefined)
  h.loadDecks.mockReset().mockResolvedValue(undefined)
  h.stopPolling.mockReset()
})

describe('LearnTab', () => {
  it('renders the three sub-tabs and loads the space’s study artifacts', async () => {
    const w = mountLearn()
    await flushPromises()

    const tabs = w.findAll('[role="tab"]').map((b) => b.text())
    expect(tabs).toEqual(['Guides', 'Quizzes', 'Flashcards'])
    expect(h.loadAll).toHaveBeenCalledWith(7)
    // No space picker any more — the subject comes from the workbench.
    expect(w.find('select').exists()).toBe(false)
  })

  it('shows Guides first and only mounts a pane once visited', async () => {
    const w = mountLearn()
    await flushPromises()

    expect(w.find('.GuidesTab').exists()).toBe(true)
    expect(w.find('.QuizzesTab').exists()).toBe(false)

    await openPane(w, 'Quizzes')
    expect(w.find('.QuizzesTab').exists()).toBe(true)
    // Guides stays mounted (hidden) so an open reader/runner survives.
    expect(w.find('.GuidesTab').exists()).toBe(true)
  })

  it('gates on the missing-AI-key state and links to settings (not /profile)', async () => {
    h.hasAnyAiKey = false
    const w = mountLearn()
    await flushPromises()

    expect(w.text()).toContain('Add an AI API key to generate study tools')
    const link = w.findComponent(RouterLinkStub)
    expect(link.props('to')).toEqual({ name: 'settings' })
  })

  it('hides the key banner when the account has a key', async () => {
    const w = mountLearn()
    await flushPromises()
    expect(w.text()).not.toContain('Add an AI API key')
  })

  it('passes the open material down as the default generation scope', async () => {
    const w = mountLearn({ selectedDocumentId: 42 })
    await flushPromises()
    expect(w.findComponent({ name: 'GuidesTab' }).props('defaultDocumentId')).toBe(42)
  })

  it('passes an open folder down as the default generation scope', async () => {
    const w = mountLearn({ selectedFolderId: 9 })
    await flushPromises()
    expect(w.findComponent({ name: 'GuidesTab' }).props('defaultFolderId')).toBe(9)
  })

  it('cancels generation polling on unmount', async () => {
    const w = mountLearn()
    await flushPromises()
    w.unmount()
    expect(h.stopPolling).toHaveBeenCalled()
  })
})

describe('LearnTab — per-pane loading', () => {
  it('renders the sub-tab strip immediately, even with nothing loaded', async () => {
    h.entry = entry({
      guidesLoading: true,
      quizzesLoading: true,
      decksLoading: true,
      guidesLoaded: false,
      quizzesLoaded: false,
      decksLoaded: false,
    })
    const w = mountLearn()
    await flushPromises()

    expect(w.findAll('[role="tab"]').map((b) => b.text())).toEqual([
      'Guides',
      'Quizzes',
      'Flashcards',
    ])
  })

  it('renders Guides while Flashcards is still loading — the headline fix', async () => {
    h.entry = entry({
      guides: [{ id: 1 }],
      guidesLoaded: true,
      decksLoading: true,
      decksLoaded: false,
    })
    const w = mountLearn()
    await flushPromises()
    await openPane(w, 'Flashcards')

    // Guides committed…
    expect(w.find('.GuidesTab').exists()).toBe(true)
    // …while Flashcards shows its own skeleton and no pane.
    expect(w.find('[data-testid="study-skeleton"]').exists()).toBe(true)
    expect(w.find('.FlashcardsTab').exists()).toBe(false)
  })

  it('does not flash a skeleton over a cached list during a revalidate', async () => {
    h.entry = entry({ guides: [{ id: 1 }], guidesLoading: true, guidesLoaded: true })
    const w = mountLearn()
    await flushPromises()

    expect(w.find('.GuidesTab').exists()).toBe(true)
    expect(w.find('[data-testid="study-skeleton"]').exists()).toBe(false)
  })

  it('shows a failed list’s error inside its own pane, leaving the others alone', async () => {
    h.entry = entry({
      guides: [{ id: 1 }],
      decksLoaded: false,
      decksError: "Couldn't load flashcards.",
    })
    const w = mountLearn()
    await flushPromises()

    // Guides is unaffected and shows no error.
    expect(w.find('.GuidesTab').exists()).toBe(true)
    expect(w.findAll('[role="alert"]')).toHaveLength(0)

    await openPane(w, 'Flashcards')
    expect(w.find('[role="alert"]').text()).toContain("Couldn't load flashcards.")
    expect(w.find('.FlashcardsTab').exists()).toBe(false)
  })

  it('retries only the failed list', async () => {
    h.entry = entry({ decksLoaded: false, decksError: "Couldn't load flashcards." })
    const w = mountLearn()
    await flushPromises()
    await openPane(w, 'Flashcards')

    await w
      .findAll('button')
      .find((b) => b.text() === 'Retry')
      ?.trigger('click')

    expect(h.loadDecks).toHaveBeenCalledWith(7)
    expect(h.loadGuides).not.toHaveBeenCalled()
    expect(h.loadQuizzes).not.toHaveBeenCalled()
  })
})
