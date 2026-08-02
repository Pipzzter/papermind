<script setup lang="ts">
/**
 * Flashcards tab: deck list with due badges + a "Generate deck" flow with a
 * card-count slider. Reviewing a completed deck opens the ReviewSession; on
 * return the deck list is refreshed so due counts update.
 */
import { ref, computed } from 'vue'
import { useStudyStore } from '@/stores/study'
import { ApiError } from '@/api/client'
import GenerateModal from '@/components/study/GenerateModal.vue'
import ReviewSession from '@/components/study/ReviewSession.vue'
import StatusBadge from '@/components/study/StatusBadge.vue'
import ConfirmModal from '@/components/ui/ConfirmModal.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import { useToast } from '@/composables/useToast'
import type { AiProvider, StudyScope } from '@/types'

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

const openDeck = ref<{ id: number; name: string } | null>(null)
const showModal = ref(false)
const submitting = ref(false)
const modalError = ref('')
const maxCards = ref(30)
const toast = useToast()
const pendingDelete = ref<{ id: number; name: string } | null>(null)
const deleting = ref(false)

const decks = computed(() => study.studyFor(props.subjectId).decks)

async function onGenerate(payload: {
  scope: StudyScope
  name: string
  provider: AiProvider | null
}) {
  submitting.value = true
  modalError.value = ''
  try {
    await study.createDeck({
      ...payload.scope,
      name: payload.name || undefined,
      max_cards: maxCards.value,
      provider: payload.provider,
    })
    showModal.value = false
  } catch (e) {
    modalError.value = e instanceof ApiError ? e.message : 'Could not start generation.'
  } finally {
    submitting.value = false
  }
}

function askRemove(d: { id: number; name: string }) {
  pendingDelete.value = { id: d.id, name: d.name }
}

async function confirmRemove() {
  if (!pendingDelete.value || deleting.value) return
  deleting.value = true
  try {
    await study.deleteDeck(props.subjectId, pendingDelete.value.id)
    toast.success('Flashcard deck deleted.')
    pendingDelete.value = null
  } catch (e) {
    toast.error(e instanceof ApiError ? e.message : 'Could not delete the deck.')
  } finally {
    deleting.value = false
  }
}

async function closeReview() {
  openDeck.value = null
  // Refresh so due counts reflect the review session.
  await study.refreshDecks(props.subjectId).catch(() => {})
}
</script>

<template>
  <ReviewSession
    v-if="openDeck"
    :deck-id="openDeck.id"
    :deck-name="openDeck.name"
    @back="closeReview"
  />

  <div v-else>
    <div class="mb-4 flex items-center justify-between">
      <p class="text-sm text-ink-muted">
        Spaced-repetition flashcards (SM-2) generated from your material.
      </p>
      <button type="button" class="btn-primary px-4 py-2 text-sm" @click="showModal = true">
        <AppIcon name="sparkles" class="h-4 w-4" /> Generate deck
      </button>
    </div>

    <div
      v-if="decks.length === 0"
      class="card grid place-items-center gap-3 px-6 py-16 text-center"
    >
      <span class="grid h-14 w-14 place-items-center rounded-2xl bg-accent/12 text-accent-ink">
        <AppIcon name="cards" class="h-7 w-7" />
      </span>
      <div>
        <p class="font-display text-lg font-semibold text-ink">No flashcard decks yet</p>
        <p class="mt-1 text-sm text-ink-muted">
          Generate a deck and review it with spaced repetition.
        </p>
      </div>
      <button type="button" class="btn-primary mt-2 px-4 py-2 text-sm" @click="showModal = true">
        <AppIcon name="sparkles" class="h-4 w-4" /> Generate your first deck
      </button>
    </div>

    <ul v-else class="space-y-2.5">
      <li v-for="d in decks" :key="d.id" class="card flex items-center justify-between gap-4 p-4">
        <div class="flex min-w-0 items-center gap-3">
          <AppIcon name="cards" class="h-5 w-5 shrink-0 text-accent-ink" />
          <div class="min-w-0">
            <p class="truncate font-medium text-ink">{{ d.name }}</p>
            <p class="text-xs text-ink-muted">
              <template v-if="d.status === 'completed'">
                {{ d.card_count }} card{{ d.card_count === 1 ? '' : 's' }}
              </template>
              <span v-else-if="d.status === 'failed'" class="text-danger">
                {{ d.error_message || 'Generation failed' }}
              </span>
            </p>
          </div>
        </div>
        <div class="flex shrink-0 items-center gap-3">
          <span
            v-if="d.status === 'completed' && d.due_count > 0"
            class="inline-flex items-center gap-1 rounded-full border border-accent/30 bg-accent/10 px-2.5 py-0.5 text-[0.7rem] font-medium text-accent-ink"
          >
            {{ d.due_count }} due
          </span>
          <StatusBadge v-else :status="d.status" />
          <button
            v-if="d.status === 'completed'"
            type="button"
            class="btn-ghost px-3 py-1.5 text-sm"
            @click="openDeck = { id: d.id, name: d.name }"
          >
            Review <AppIcon name="arrow-right" class="h-4 w-4" />
          </button>
          <button
            type="button"
            class="rounded-lg p-1.5 text-ink-muted transition-colors hover:bg-danger/10 hover:text-danger disabled:opacity-50"
            aria-label="Delete deck"
            :disabled="deleting && pendingDelete?.id === d.id"
            @click="askRemove(d)"
          >
            <AppIcon name="trash" class="h-4 w-4" />
          </button>
        </div>
      </li>
    </ul>

    <GenerateModal
      :open="showModal"
      title="Generate flashcard deck"
      :subject-id="subjectId"
      :default-document-id="defaultDocumentId"
      :default-folder-id="defaultFolderId"
      name-label="Deck name"
      name-placeholder="e.g. Key terms"
      :submitting="submitting"
      :error="modalError"
      @close="showModal = false"
      @submit="onGenerate"
    >
      <template #options>
        <div>
          <label class="mb-1.5 block text-xs font-medium text-ink-muted">
            Max cards: <span class="text-ink">{{ maxCards }}</span>
          </label>
          <input
            v-model.number="maxCards"
            type="range"
            min="5"
            max="50"
            step="5"
            class="w-full accent-[var(--color-accent-strong)]"
          />
        </div>
      </template>
    </GenerateModal>

    <ConfirmModal
      v-if="pendingDelete"
      title="Delete flashcard deck?"
      :message="`“${pendingDelete.name}” and all its cards will be permanently deleted. This can’t be undone.`"
      confirm-label="Delete"
      danger
      :loading="deleting"
      @confirm="confirmRemove"
      @cancel="pendingDelete = null"
    />
  </div>
</template>
