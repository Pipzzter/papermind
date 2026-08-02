<script setup lang="ts">
/**
 * LearnTab — study at the level of a Space (refactor-v4 · 06-space-workbench §4).
 *
 * This is the old `StudyPage` minus its space picker: the subject is the space
 * you are already in, so Guides / Quizzes / Flashcards just render for
 * `subjectId`. Sub-tab state is local and the three panes stay mounted (v-show)
 * so an open quiz attempt or review session survives a sub-tab switch.
 *
 * Generation needs a bring-your-own AI key: when the account has none we show
 * the same banner the chat/upload surfaces use, now pointing at `/settings`
 * (the `/profile` route is a redirect stub in v4).
 *
 * The store (`stores/study.ts`) is already keyed by subject id and owns the
 * generation polling; we only tell it which subject to load and cancel its
 * timers when the space changes or the workbench unmounts.
 *
 * Loading is PER PANE (fixes-v5 §05.2). The sub-tab strip renders immediately —
 * it is static, and seeing the tabs is most of what makes this feel responsive —
 * and each pane skeletons on its own flag, so Guides is no longer held hostage
 * by the slowest list. A pane that has loaded before keeps rendering its cached
 * list while a background revalidate runs, and a failed list shows its error
 * inside its own pane rather than blanking the page.
 */
import { ref, computed, watch, onUnmounted } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useStudyStore } from '@/stores/study'
import AppIcon from '@/components/ui/AppIcon.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'
import GuidesTab from '@/components/study/GuidesTab.vue'
import QuizzesTab from '@/components/study/QuizzesTab.vue'
import FlashcardsTab from '@/components/study/FlashcardsTab.vue'
import StudyListSkeleton from '@/components/study/StudyListSkeleton.vue'

type LearnPane = 'guides' | 'quizzes' | 'flashcards'

const props = defineProps<{
  subjectId: number
  /**
   * The material currently open in the workbench, if any. Seeds the generate
   * modal's scope to "this document" — the "study this doc" entry point.
   */
  selectedDocumentId?: number | null
  /** Folder open in the workbench, if any. Seeds the generate scope to it. */
  selectedFolderId?: number | null
}>()

const auth = useAuthStore()
const study = useStudyStore()

const activePane = ref<LearnPane>('guides')
/** Panes stay mounted once visited so runners/sessions survive a sub-tab switch. */
const visited = ref<Set<LearnPane>>(new Set<LearnPane>(['guides']))

const PANES: { id: LearnPane; label: string; icon: 'book-open' | 'quiz' | 'cards' }[] = [
  { id: 'guides', label: 'Guides', icon: 'book-open' },
  { id: 'quizzes', label: 'Quizzes', icon: 'quiz' },
  { id: 'flashcards', label: 'Flashcards', icon: 'cards' },
]

/** Any provider key unlocks generation — the gate is never Gemini-specific. */
const hasAiKey = computed(() => auth.hasAnyAiKey)
const entry = computed(() => study.studyFor(props.subjectId))

/**
 * What one pane should show. `skeleton` only while a FIRST load is in flight —
 * a revalidate over a cached list must not flash a placeholder. `pane` stays
 * true once loaded so an open reader/runner is never torn down by a later
 * background failure; that failure surfaces as a banner above it instead.
 */
function paneState(loading: boolean, loaded: boolean, error: string) {
  const skeleton = loading && !loaded
  return { skeleton, error, pane: loaded || (!skeleton && !error) }
}

const guidesState = computed(() =>
  paneState(entry.value.guidesLoading, entry.value.guidesLoaded, entry.value.guidesError),
)
const quizzesState = computed(() =>
  paneState(entry.value.quizzesLoading, entry.value.quizzesLoaded, entry.value.quizzesError),
)
const flashcardsState = computed(() =>
  paneState(entry.value.decksLoading, entry.value.decksLoaded, entry.value.decksError),
)

function show(pane: LearnPane) {
  activePane.value = pane
  if (!visited.value.has(pane)) visited.value = new Set(visited.value).add(pane)
}

const retry: Record<LearnPane, () => void> = {
  guides: () => void study.loadGuides(props.subjectId),
  quizzes: () => void study.loadQuizzes(props.subjectId),
  flashcards: () => void study.loadDecks(props.subjectId),
}

watch(
  () => props.subjectId,
  (id, prev) => {
    if (prev !== undefined) study.stopPolling()
    // `loadAll` is freshness-guarded, so this is usually free after SpaceTabs
    // has already prefetched on hover/idle.
    study.loadAll(id).catch(() => {})
  },
  { immediate: true },
)

// Cancel every generation-polling loop when the workbench tears down, so timers
// don't keep fetching + mutating the store after the user navigates away.
onUnmounted(() => study.stopPolling())
</script>

<template>
  <div class="flex h-full min-h-0 flex-col">
    <!-- Sub-tabs. Rendered immediately, never behind a loading gate. -->
    <div class="flex shrink-0 items-center gap-1 border-b border-line px-2" role="tablist">
      <button
        v-for="p in PANES"
        :key="p.id"
        type="button"
        role="tab"
        :aria-selected="activePane === p.id"
        class="relative inline-flex items-center gap-1.5 px-3 py-2 text-sm font-medium transition-colors after:pointer-events-none after:absolute after:inset-x-2 after:-bottom-px after:h-0.5 after:rounded-full after:bg-accent after:transition-opacity"
        :class="
          activePane === p.id
            ? 'text-ink after:opacity-100'
            : 'text-ink-muted hover:text-ink after:opacity-0'
        "
        @click="show(p.id)"
      >
        <AppIcon :name="p.icon" class="h-4 w-4" />
        {{ p.label }}
      </button>
    </div>

    <div class="scroll-thin min-h-0 flex-1 overflow-y-auto px-4 py-4">
      <!-- No-key banner -->
      <div
        v-if="!hasAiKey"
        class="mb-4 flex items-start gap-3 rounded-xl2 border border-accent/30 bg-accent/10 p-3.5"
      >
        <AppIcon name="key" class="mt-0.5 h-5 w-5 shrink-0 text-accent-ink" />
        <div class="text-sm">
          <p class="font-medium text-ink">Add an AI API key to generate study tools</p>
          <p class="mt-0.5 text-ink-muted">
            Guides, quizzes, and flashcards are generated with your own key.
            <RouterLink
              :to="{ name: 'settings' }"
              class="font-medium text-accent-ink underline underline-offset-2 hover:text-accent"
            >
              Add it in settings
            </RouterLink>
            .
          </p>
        </div>
      </div>

      <!-- Guides -->
      <div v-if="visited.has('guides')" v-show="activePane === 'guides'">
        <StudyListSkeleton v-if="guidesState.skeleton" />
        <div v-else-if="guidesState.error" class="mb-4 space-y-2.5">
          <AlertBanner :message="guidesState.error" />
          <button type="button" class="btn-outline px-3 py-1.5 text-sm" @click="retry.guides()">
            <AppIcon name="refresh" class="h-4 w-4" /> Retry
          </button>
        </div>
        <GuidesTab
          v-if="guidesState.pane"
          :subject-id="subjectId"
          :default-document-id="selectedDocumentId ?? null"
          :default-folder-id="selectedFolderId ?? null"
        />
      </div>

      <!-- Quizzes -->
      <div v-if="visited.has('quizzes')" v-show="activePane === 'quizzes'">
        <StudyListSkeleton v-if="quizzesState.skeleton" />
        <div v-else-if="quizzesState.error" class="mb-4 space-y-2.5">
          <AlertBanner :message="quizzesState.error" />
          <button type="button" class="btn-outline px-3 py-1.5 text-sm" @click="retry.quizzes()">
            <AppIcon name="refresh" class="h-4 w-4" /> Retry
          </button>
        </div>
        <QuizzesTab
          v-if="quizzesState.pane"
          :subject-id="subjectId"
          :default-document-id="selectedDocumentId ?? null"
          :default-folder-id="selectedFolderId ?? null"
        />
      </div>

      <!-- Flashcards -->
      <div v-if="visited.has('flashcards')" v-show="activePane === 'flashcards'">
        <StudyListSkeleton v-if="flashcardsState.skeleton" />
        <div v-else-if="flashcardsState.error" class="mb-4 space-y-2.5">
          <AlertBanner :message="flashcardsState.error" />
          <button type="button" class="btn-outline px-3 py-1.5 text-sm" @click="retry.flashcards()">
            <AppIcon name="refresh" class="h-4 w-4" /> Retry
          </button>
        </div>
        <FlashcardsTab
          v-if="flashcardsState.pane"
          :subject-id="subjectId"
          :default-document-id="selectedDocumentId ?? null"
          :default-folder-id="selectedFolderId ?? null"
        />
      </div>
    </div>
  </div>
</template>
