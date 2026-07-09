<script setup lang="ts">
/**
 * Flashcard review mode (SM-2).
 *
 * Fetches the due batch, shows one card front-first; Space (or click) flips to
 * reveal the back + source page. Then four grade buttons — Again/Hard/Good/Easy
 * (keyboard 1–4) — submit the SM-2 grade, reschedule the card server-side, and
 * advance. When the batch is exhausted it refetches; an empty batch ends the
 * session with a summary. Keyboard shortcuts are bound only while active.
 */
import { ref, watch, computed, onMounted, onBeforeUnmount } from 'vue'
import { studyApi } from '@/api/services'
import AppIcon from '@/components/ui/AppIcon.vue'
import type { Flashcard, ReviewGradeValue } from '@/types'

const props = defineProps<{ deckId: number; deckName: string }>()
const emit = defineEmits<{ back: [] }>()

const queue = ref<Flashcard[]>([])
const current = ref<Flashcard | null>(null)
const flipped = ref(false)
const loading = ref(false)
const submitting = ref(false)
const error = ref('') // fatal load error (replaces the session)
const gradeError = ref('') // transient save error (shown inline, card stays)
const reviewedCount = ref(0)
const finished = ref(false)

const grades: { value: ReviewGradeValue; label: string; key: string; tone: string }[] = [
  { value: 0, label: 'Again', key: '1', tone: 'text-danger border-danger/40 hover:bg-danger/10' },
  { value: 3, label: 'Hard', key: '2', tone: 'text-ink-soft border-line hover:bg-surface-hover' },
  { value: 4, label: 'Good', key: '3', tone: 'text-accent-soft border-accent/40 hover:bg-accent/10' },
  { value: 5, label: 'Easy', key: '4', tone: 'text-success border-success/40 hover:bg-success/10' },
]

const remaining = computed(() => queue.value.length + (current.value ? 1 : 0))

async function loadBatch() {
  loading.value = true
  error.value = ''
  try {
    const res = await studyApi.reviewNext(props.deckId, 20)
    queue.value = res.cards
    advance()
  } catch {
    error.value = 'Could not load cards to review.'
  } finally {
    loading.value = false
  }
}

function advance() {
  flipped.value = false
  gradeError.value = ''
  const next = queue.value.shift()
  if (next) {
    current.value = next
  } else {
    current.value = null
    finished.value = true
  }
}

async function grade(value: ReviewGradeValue) {
  if (!current.value || submitting.value) return
  submitting.value = true
  gradeError.value = ''
  const cardId = current.value.id
  try {
    await studyApi.submitReview(props.deckId, cardId, value)
    reviewedCount.value += 1
    if (queue.value.length === 0) {
      // Batch drained — try to fetch more; if none, we finish.
      const res = await studyApi.reviewNext(props.deckId, 20)
      queue.value = res.cards
    }
    advance()
  } catch {
    // Keep the current card visible so the user can retry grading it,
    // instead of replacing the whole session with a fatal error.
    gradeError.value = 'Could not save your review. Try again.'
  } finally {
    submitting.value = false
  }
}

function flip() {
  if (current.value) flipped.value = !flipped.value
}

function onKey(e: KeyboardEvent) {
  if (finished.value || !current.value) return
  if (e.code === 'Space') {
    e.preventDefault()
    flip()
    return
  }
  if (flipped.value) {
    const g = grades.find((x) => x.key === e.key)
    if (g) {
      e.preventDefault()
      grade(g.value)
    }
  }
}

onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))

watch(() => props.deckId, () => {
  reviewedCount.value = 0
  finished.value = false
  loadBatch()
}, { immediate: true })

function sourceLabel(card: Flashcard): string {
  if (!card.source_filename) return ''
  return card.source_page != null
    ? `${card.source_filename}, p. ${card.source_page + 1}`
    : card.source_filename
}
</script>

<template>
  <div class="animate-fade-in">
    <div class="mb-4 flex items-center justify-between">
      <button type="button" class="btn-ghost px-3 py-1.5 text-sm" @click="emit('back')">
        <AppIcon name="arrow-left" class="h-4 w-4" /> Back to decks
      </button>
      <p v-if="current" class="text-sm text-ink-muted">{{ remaining }} left</p>
    </div>

    <h1 class="mb-6 text-xl font-semibold text-ink">{{ deckName }}</h1>

    <div v-if="loading" class="flex items-center gap-2 py-16 text-ink-muted">
      <AppIcon name="spinner" class="h-5 w-5 animate-spin" /> Loading cards…
    </div>
    <p v-else-if="error" class="py-16 text-center text-danger">{{ error }}</p>

    <!-- Session summary -->
    <div
      v-else-if="finished"
      class="card grid place-items-center gap-3 px-6 py-16 text-center"
    >
      <AppIcon name="check" class="h-10 w-10 text-success" />
      <div>
        <p class="text-lg font-semibold text-ink">All caught up!</p>
        <p class="mt-1 text-sm text-ink-muted">
          You reviewed {{ reviewedCount }} card{{ reviewedCount === 1 ? '' : 's' }}. Nothing
          else is due right now.
        </p>
      </div>
      <button type="button" class="btn-ghost mt-2 px-4 py-2 text-sm" @click="emit('back')">
        Done
      </button>
    </div>

    <!-- Card -->
    <div v-else-if="current" class="mx-auto max-w-2xl">
      <button
        type="button"
        class="card grid min-h-[16rem] w-full place-items-center p-8 text-center transition-colors hover:border-line-strong"
        @click="flip"
      >
        <div>
          <p class="mb-2 text-xs uppercase tracking-wide text-ink-faint">
            {{ flipped ? 'Answer' : 'Question' }}
          </p>
          <p class="text-lg text-ink" :class="flipped ? 'text-ink-soft' : 'font-medium'">
            {{ flipped ? current.back : current.front }}
          </p>
          <p
            v-if="flipped && current.source_filename"
            class="mt-4 text-xs text-ink-faint"
          >
            <AppIcon name="document" class="mr-1 inline h-3.5 w-3.5" />
            {{ sourceLabel(current) }}
          </p>
        </div>
      </button>

      <p class="mt-3 text-center text-xs text-ink-faint">
        <template v-if="!flipped">Press <kbd>Space</kbd> or click to reveal</template>
        <template v-else>How well did you know it?</template>
      </p>

      <p
        v-if="gradeError"
        class="mt-3 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-center text-xs text-danger"
        role="alert"
      >
        {{ gradeError }}
      </p>

      <div v-if="flipped" class="mt-4 grid grid-cols-4 gap-2">
        <button
          v-for="g in grades"
          :key="g.value"
          type="button"
          class="flex flex-col items-center gap-1 rounded-xl border bg-surface-soft py-3 text-sm font-medium transition-colors"
          :class="g.tone"
          :disabled="submitting"
          @click="grade(g.value)"
        >
          {{ g.label }}
          <span class="text-[0.65rem] text-ink-faint">{{ g.key }}</span>
        </button>
      </div>
    </div>
  </div>
</template>
