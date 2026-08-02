<script setup lang="ts">
/**
 * Quizzes tab: list of the subject's quizzes + a "Generate quiz" flow with a
 * question-count slider and MCQ/short/mixed selector. Starting a completed quiz
 * opens the QuizRunner.
 */
import { ref, computed } from 'vue'
import { useStudyStore } from '@/stores/study'
import { ApiError } from '@/api/client'
import GenerateModal from '@/components/study/GenerateModal.vue'
import QuizRunner from '@/components/study/QuizRunner.vue'
import StatusBadge from '@/components/study/StatusBadge.vue'
import ConfirmModal from '@/components/ui/ConfirmModal.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import { useToast } from '@/composables/useToast'
import type { AiProvider, StudyScope, QuestionMix } from '@/types'

const props = withDefaults(
  defineProps<{
    subjectId: number
    /** Material open in the workbench — seeds the generate modal's scope. */
    defaultDocumentId?: number | null
    /** Folder open in the workbench — seeds the modal's scope when no doc is. */
    defaultFolderId?: number | null
  }>(),
  { defaultDocumentId: null, defaultFolderId: null },
)
const study = useStudyStore()

const openQuiz = ref<{ id: number; title: string } | null>(null)
const showModal = ref(false)
const submitting = ref(false)
const modalError = ref('')

const numQuestions = ref(10)
const questionMix = ref<QuestionMix>('mixed')
const toast = useToast()
const pendingDelete = ref<{ id: number; title: string } | null>(null)
const deleting = ref(false)

const quizzes = computed(() => study.studyFor(props.subjectId).quizzes)

async function onGenerate(payload: {
  scope: StudyScope
  name: string
  provider: AiProvider | null
}) {
  submitting.value = true
  modalError.value = ''
  try {
    await study.createQuiz({
      ...payload.scope,
      title: payload.name || undefined,
      num_questions: numQuestions.value,
      question_mix: questionMix.value,
      provider: payload.provider,
    })
    showModal.value = false
  } catch (e) {
    modalError.value = e instanceof ApiError ? e.message : 'Could not start generation.'
  } finally {
    submitting.value = false
  }
}

function askRemove(q: { id: number; title: string }) {
  pendingDelete.value = { id: q.id, title: q.title }
}

async function confirmRemove() {
  if (!pendingDelete.value || deleting.value) return
  deleting.value = true
  try {
    await study.deleteQuiz(props.subjectId, pendingDelete.value.id)
    toast.success('Quiz deleted.')
    pendingDelete.value = null
  } catch (e) {
    toast.error(e instanceof ApiError ? e.message : 'Could not delete the quiz.')
  } finally {
    deleting.value = false
  }
}

const mixes: { value: QuestionMix; label: string }[] = [
  { value: 'mixed', label: 'Mixed' },
  { value: 'mcq', label: 'Multiple choice' },
  { value: 'short_answer', label: 'Short answer' },
]
</script>

<template>
  <QuizRunner
    v-if="openQuiz"
    :quiz-id="openQuiz.id"
    :title="openQuiz.title"
    @back="openQuiz = null"
  />

  <div v-else>
    <div class="mb-4 flex items-center justify-between">
      <p class="text-sm text-ink-muted">Practice quizzes with instant grading and explanations.</p>
      <button type="button" class="btn-primary px-4 py-2 text-sm" @click="showModal = true">
        <AppIcon name="sparkles" class="h-4 w-4" /> Generate quiz
      </button>
    </div>

    <div
      v-if="quizzes.length === 0"
      class="card grid place-items-center gap-3 px-6 py-16 text-center"
    >
      <span class="grid h-14 w-14 place-items-center rounded-2xl bg-accent/12 text-accent-ink">
        <AppIcon name="quiz" class="h-7 w-7" />
      </span>
      <div>
        <p class="font-display text-lg font-semibold text-ink">No quizzes yet</p>
        <p class="mt-1 text-sm text-ink-muted">Generate a quiz to test yourself on this space.</p>
      </div>
      <button type="button" class="btn-primary mt-2 px-4 py-2 text-sm" @click="showModal = true">
        <AppIcon name="sparkles" class="h-4 w-4" /> Generate your first quiz
      </button>
    </div>

    <ul v-else class="space-y-2.5">
      <li v-for="q in quizzes" :key="q.id" class="card flex items-center justify-between gap-4 p-4">
        <div class="flex min-w-0 items-center gap-3">
          <AppIcon name="quiz" class="h-5 w-5 shrink-0 text-accent-ink" />
          <div class="min-w-0">
            <p class="truncate font-medium text-ink">{{ q.title }}</p>
            <p class="text-xs text-ink-muted">
              <template v-if="q.status === 'completed'">
                {{ q.question_count }} question{{ q.question_count === 1 ? '' : 's' }}
              </template>
              <span v-else-if="q.status === 'failed'" class="text-danger">
                {{ q.error_message || 'Generation failed' }}
              </span>
            </p>
          </div>
        </div>
        <div class="flex shrink-0 items-center gap-3">
          <StatusBadge :status="q.status" />
          <button
            v-if="q.status === 'completed'"
            type="button"
            class="btn-ghost px-3 py-1.5 text-sm"
            @click="openQuiz = { id: q.id, title: q.title }"
          >
            Start <AppIcon name="arrow-right" class="h-4 w-4" />
          </button>
          <button
            type="button"
            class="rounded-lg p-1.5 text-ink-muted transition-colors hover:bg-danger/10 hover:text-danger disabled:opacity-50"
            aria-label="Delete quiz"
            :disabled="deleting && pendingDelete?.id === q.id"
            @click="askRemove(q)"
          >
            <AppIcon name="trash" class="h-4 w-4" />
          </button>
        </div>
      </li>
    </ul>

    <GenerateModal
      :open="showModal"
      title="Generate quiz"
      :subject-id="subjectId"
      :default-document-id="defaultDocumentId"
      :default-folder-id="defaultFolderId"
      name-label="Quiz title"
      name-placeholder="e.g. Chapter 3 practice"
      :submitting="submitting"
      :error="modalError"
      @close="showModal = false"
      @submit="onGenerate"
    >
      <template #options>
        <div>
          <label class="mb-1.5 block text-xs font-medium text-ink-muted">
            Number of questions: <span class="text-ink">{{ numQuestions }}</span>
          </label>
          <input
            v-model.number="numQuestions"
            type="range"
            min="5"
            max="20"
            step="1"
            class="w-full accent-[var(--color-accent-strong)]"
          />
        </div>
        <div>
          <label class="mb-1.5 block text-xs font-medium text-ink-muted">Question type</label>
          <div class="flex flex-wrap gap-2">
            <button
              v-for="m in mixes"
              :key="m.value"
              type="button"
              class="rounded-xl border px-3 py-1.5 text-sm font-medium transition-colors"
              :class="
                questionMix === m.value
                  ? 'border-accent/40 bg-accent/10 text-accent-ink'
                  : 'border-line bg-surface-soft text-ink-muted hover:text-ink'
              "
              @click="questionMix = m.value"
            >
              {{ m.label }}
            </button>
          </div>
        </div>
      </template>
    </GenerateModal>

    <ConfirmModal
      v-if="pendingDelete"
      title="Delete quiz?"
      :message="`“${pendingDelete.title}” and any attempts will be permanently deleted. This can’t be undone.`"
      confirm-label="Delete"
      danger
      :loading="deleting"
      @confirm="confirmRemove"
      @cancel="pendingDelete = null"
    />
  </div>
</template>
