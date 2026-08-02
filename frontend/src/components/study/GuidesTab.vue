<script setup lang="ts">
/**
 * Guides tab: a list of the subject's study guides + a "Generate guide" flow.
 * Opening a completed guide swaps to the GuideReader. Generation shows a live
 * status chip (store polls until terminal).
 */
import { ref, computed } from 'vue'
import { useStudyStore } from '@/stores/study'
import { ApiError } from '@/api/client'
import GenerateModal from '@/components/study/GenerateModal.vue'
import GuideReader from '@/components/study/GuideReader.vue'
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

const openGuideId = ref<number | null>(null)
const showModal = ref(false)
const submitting = ref(false)
const modalError = ref('')
const toast = useToast()
const pendingDelete = ref<{ id: number; title: string } | null>(null)
const deleting = ref(false)

const guides = computed(() => study.studyFor(props.subjectId).guides)

async function onGenerate(payload: {
  scope: StudyScope
  name: string
  provider: AiProvider | null
}) {
  submitting.value = true
  modalError.value = ''
  try {
    await study.createGuide({
      ...payload.scope,
      title: payload.name || undefined,
      provider: payload.provider,
    })
    showModal.value = false
  } catch (e) {
    modalError.value =
      e instanceof ApiError ? e.message : 'Could not start generation. Please try again.'
  } finally {
    submitting.value = false
  }
}

function askRemove(g: { id: number; title: string }) {
  pendingDelete.value = { id: g.id, title: g.title }
}

async function confirmRemove() {
  if (!pendingDelete.value || deleting.value) return
  deleting.value = true
  try {
    await study.deleteGuide(props.subjectId, pendingDelete.value.id)
    toast.success('Study guide deleted.')
    pendingDelete.value = null
  } catch (e) {
    toast.error(e instanceof ApiError ? e.message : 'Could not delete the guide.')
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <GuideReader v-if="openGuideId !== null" :guide-id="openGuideId" @back="openGuideId = null" />

  <div v-else>
    <div class="mb-4 flex items-center justify-between">
      <p class="text-sm text-ink-muted">
        Auto-generated study guides that summarise your material with page references.
      </p>
      <button type="button" class="btn-primary px-4 py-2 text-sm" @click="showModal = true">
        <AppIcon name="sparkles" class="h-4 w-4" /> Generate guide
      </button>
    </div>

    <!-- Empty state -->
    <div
      v-if="guides.length === 0"
      class="card grid place-items-center gap-3 px-6 py-16 text-center"
    >
      <span class="grid h-14 w-14 place-items-center rounded-2xl bg-accent/12 text-accent-ink">
        <AppIcon name="book-open" class="h-7 w-7" />
      </span>
      <div>
        <p class="font-display text-lg font-semibold text-ink">No study guides yet</p>
        <p class="mt-1 text-sm text-ink-muted">
          Generate one from a space, folder, or a single document.
        </p>
      </div>
      <button type="button" class="btn-primary mt-2 px-4 py-2 text-sm" @click="showModal = true">
        <AppIcon name="sparkles" class="h-4 w-4" /> Generate your first guide
      </button>
    </div>

    <!-- List -->
    <ul v-else class="space-y-2.5">
      <li v-for="g in guides" :key="g.id" class="card flex items-center justify-between gap-4 p-4">
        <button
          type="button"
          class="flex min-w-0 flex-1 items-center gap-3 text-left"
          :disabled="g.status !== 'completed'"
          :class="g.status === 'completed' ? 'cursor-pointer' : 'cursor-default'"
          @click="g.status === 'completed' && (openGuideId = g.id)"
        >
          <AppIcon name="book-open" class="h-5 w-5 shrink-0 text-accent-ink" />
          <div class="min-w-0">
            <p class="truncate font-medium text-ink">{{ g.title }}</p>
            <p v-if="g.status === 'failed' && g.error_message" class="truncate text-xs text-danger">
              {{ g.error_message }}
            </p>
          </div>
        </button>
        <div class="flex shrink-0 items-center gap-3">
          <StatusBadge :status="g.status" />
          <button
            type="button"
            class="rounded-lg p-1.5 text-ink-muted transition-colors hover:bg-danger/10 hover:text-danger disabled:opacity-50"
            aria-label="Delete guide"
            :disabled="deleting && pendingDelete?.id === g.id"
            @click="askRemove(g)"
          >
            <AppIcon name="trash" class="h-4 w-4" />
          </button>
        </div>
      </li>
    </ul>

    <GenerateModal
      :open="showModal"
      title="Generate study guide"
      :subject-id="subjectId"
      :default-document-id="defaultDocumentId"
      :default-folder-id="defaultFolderId"
      name-label="Guide title"
      name-placeholder="e.g. Thermodynamics overview"
      :submitting="submitting"
      :error="modalError"
      @close="showModal = false"
      @submit="onGenerate"
    />

    <ConfirmModal
      v-if="pendingDelete"
      title="Delete study guide?"
      :message="`“${pendingDelete.title}” will be permanently deleted. This can’t be undone.`"
      confirm-label="Delete"
      danger
      :loading="deleting"
      @confirm="confirmRemove"
      @cancel="pendingDelete = null"
    />
  </div>
</template>
