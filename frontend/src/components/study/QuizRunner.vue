<script setup lang="ts">
/**
 * Quiz taker + reviewer (all-at-once flow).
 *
 * Flow: start an attempt (loads spoiler-free questions) → the user answers every
 * question (MCQ radios; short answer text) → submit grades everything server-side
 * (MCQ locally, short answers via Gemini) → show the score + per-question review
 * with the answer key, explanation, and source page. Source pages are shown as
 * "Filename, p. N" text (a chat deep-link would need document+page query support
 * on /chat/:slug — noted for a follow-up session).
 */
import { ref, watch, computed } from 'vue'
import { studyApi } from '@/api/services'
import { ApiError } from '@/api/client'
import AppIcon from '@/components/ui/AppIcon.vue'
import type {
  QuizAttemptStart,
  QuizAttemptResult,
  AnswerSubmission,
} from '@/types'

const props = defineProps<{ quizId: number; title: string }>()
const emit = defineEmits<{ back: [] }>()

const attempt = ref<QuizAttemptStart | null>(null)
const result = ref<QuizAttemptResult | null>(null)
const answers = ref<Record<number, string>>({})
const loading = ref(false)
const submitting = ref(false)
const error = ref('')

const scorePct = computed(() =>
  result.value ? Math.round(result.value.score * 100) : 0,
)

async function begin() {
  loading.value = true
  error.value = ''
  result.value = null
  answers.value = {}
  try {
    attempt.value = await studyApi.startAttempt(props.quizId)
  } catch (e) {
    error.value =
      e instanceof ApiError && e.status === 422
        ? 'This quiz is not ready yet.'
        : 'Could not start the quiz.'
  } finally {
    loading.value = false
  }
}

watch(() => props.quizId, begin, { immediate: true })

const allAnswered = computed(() => {
  if (!attempt.value) return false
  return attempt.value.questions.every((q) => (answers.value[q.id] ?? '').trim())
})

async function submit() {
  if (!attempt.value) return
  submitting.value = true
  error.value = ''
  try {
    const payload: AnswerSubmission[] = attempt.value.questions.map((q) => ({
      question_id: q.id,
      answer: answers.value[q.id] ?? '',
    }))
    result.value = await studyApi.submitAttempt(
      props.quizId,
      attempt.value.attempt_id,
      payload,
    )
  } catch {
    error.value = 'Could not submit your answers. Please try again.'
  } finally {
    submitting.value = false
  }
}

function sourceLabel(filename: string | null, page: number | null): string {
  if (!filename) return ''
  return page != null ? `${filename}, p. ${page + 1}` : filename
}
</script>

<template>
  <div class="animate-fade-in">
    <button type="button" class="btn-ghost mb-4 px-3 py-1.5 text-sm" @click="emit('back')">
      <AppIcon name="arrow-left" class="h-4 w-4" /> Back to quizzes
    </button>

    <h1 class="mb-4 text-2xl font-semibold text-ink">{{ title }}</h1>

    <div v-if="loading" class="flex items-center gap-2 py-16 text-ink-muted">
      <AppIcon name="spinner" class="h-5 w-5 animate-spin" /> Preparing quiz…
    </div>
    <p v-else-if="error && !attempt" class="py-16 text-center text-danger">{{ error }}</p>

    <!-- Results / review -->
    <div v-else-if="result" class="space-y-5">
      <div class="card flex items-center justify-between p-6">
        <div>
          <p class="text-sm text-ink-muted">Your score</p>
          <p class="text-3xl font-bold text-ink">{{ scorePct }}%</p>
          <p class="text-sm text-ink-muted">
            {{ result.correct_count }} / {{ result.total }} correct
          </p>
        </div>
        <button type="button" class="btn-primary px-4 py-2 text-sm" @click="begin">
          <AppIcon name="refresh" class="h-4 w-4" /> Retake
        </button>
      </div>

      <div
        v-for="r in result.results"
        :key="r.question_id"
        class="card p-5"
        :class="r.is_correct ? 'border-success/30' : 'border-danger/30'"
      >
        <div class="mb-2 flex items-start justify-between gap-3">
          <p class="font-medium text-ink">{{ r.position + 1 }}. {{ r.question }}</p>
          <AppIcon
            :name="r.is_correct ? 'check' : 'x-circle'"
            class="h-5 w-5 shrink-0"
            :class="r.is_correct ? 'text-success' : 'text-danger'"
          />
        </div>
        <div class="space-y-1 text-sm">
          <p class="text-ink-soft">
            <span class="text-ink-muted">Your answer:</span>
            {{ r.given_answer || '—' }}
          </p>
          <p v-if="!r.is_correct" class="text-ink-soft">
            <span class="text-ink-muted">Correct answer:</span>
            {{ r.correct_answer }}
          </p>
          <p v-if="r.explanation" class="text-ink-muted">{{ r.explanation }}</p>
          <p v-if="r.feedback && r.type === 'short_answer'" class="text-ink-muted">
            {{ r.feedback }}
          </p>
          <p v-if="r.source_filename" class="pt-1 text-xs text-ink-faint">
            <AppIcon name="document" class="mr-1 inline h-3.5 w-3.5" />
            {{ sourceLabel(r.source_filename, r.source_page) }}
          </p>
        </div>
      </div>
    </div>

    <!-- Taking -->
    <div v-else-if="attempt" class="space-y-5">
      <div
        v-for="(q, i) in attempt.questions"
        :key="q.id"
        class="card p-5"
      >
        <p class="mb-3 font-medium text-ink">{{ i + 1 }}. {{ q.question }}</p>

        <div v-if="q.type === 'mcq' && q.options" class="space-y-2">
          <label
            v-for="opt in q.options"
            :key="opt"
            class="flex cursor-pointer items-center gap-2.5 rounded-xl border border-line bg-surface-soft px-3 py-2 text-sm text-ink-soft transition-colors hover:border-line-strong"
            :class="answers[q.id] === opt ? 'border-accent/50 bg-accent/10 text-ink' : ''"
          >
            <input
              v-model="answers[q.id]"
              type="radio"
              :name="`q-${q.id}`"
              :value="opt"
              class="accent-[var(--color-accent-strong)]"
            />
            {{ opt }}
          </label>
        </div>

        <textarea
          v-else
          v-model="answers[q.id]"
          rows="3"
          placeholder="Type your answer…"
          class="scroll-thin w-full resize-y rounded-xl border border-line bg-surface-soft px-3 py-2 text-sm text-ink placeholder:text-ink-faint focus:border-accent focus:outline-none"
        />
      </div>

      <p v-if="error" class="text-sm text-danger">{{ error }}</p>

      <div class="flex items-center justify-between">
        <p class="text-sm text-ink-muted">
          {{ Object.values(answers).filter((a) => a && a.trim()).length }} /
          {{ attempt.questions.length }} answered
        </p>
        <button
          type="button"
          class="btn-primary px-5 py-2 text-sm"
          :disabled="submitting || !allAnswered"
          @click="submit"
        >
          <AppIcon v-if="submitting" name="spinner" class="h-4 w-4 animate-spin" />
          Submit answers
        </button>
      </div>
    </div>
  </div>
</template>
