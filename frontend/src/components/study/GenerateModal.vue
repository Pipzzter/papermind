<script setup lang="ts">
/**
 * Generic "Generate…" modal shell used by all three tabs. Renders a title, an
 * optional-name field, the shared ScopePicker, a slot for per-type options
 * (question count, card count, …), and Generate/Cancel actions. Emits the chosen
 * scope + name on submit; the parent performs the actual create call.
 *
 * Built on <AppModal> so it gets a focus trap, Esc-to-close, backdrop click,
 * body-scroll lock, and focus restore for free. While `submitting`, the dialog
 * is persistent (Esc/backdrop/✕/Cancel are all disabled) so the create can't be
 * dismissed mid-flight.
 *
 * The provider choice lives HERE rather than in each tab: all three artifact
 * types share this shell, so one picker covers guides, quizzes and decks and the
 * chosen model rides out on the submit payload (null = account default).
 */
import { ref, watch } from 'vue'
import AppModal from '@/components/ui/AppModal.vue'
import ScopePicker from '@/components/study/ScopePicker.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import ProviderPicker from '@/components/ui/ProviderPicker.vue'
import type { AiProvider, StudyScope } from '@/types'

const props = withDefaults(
  defineProps<{
    open: boolean
    title: string
    subjectId: number
    nameLabel: string
    namePlaceholder: string
    submitting?: boolean
    error?: string
    /**
     * The material open in the workbench — seeds the scope to that document so
     * "generate" from an open PDF means "study this doc" (06-space-workbench §4).
     */
    defaultDocumentId?: number | null
    /** Folder open in the workbench — seeds the scope to that folder instead. */
    defaultFolderId?: number | null
  }>(),
  { defaultDocumentId: null, defaultFolderId: null },
)

const emit = defineEmits<{
  close: []
  submit: [payload: { scope: StudyScope; name: string; provider: AiProvider | null }]
}>()

/** Fresh scope for an opening dialog — seeded with the open material, if any. */
function initialScope(): StudyScope {
  const next: StudyScope = { subject_id: props.subjectId }
  if (props.defaultDocumentId != null) next.document_id = props.defaultDocumentId
  else if (props.defaultFolderId != null) next.folder_id = props.defaultFolderId
  return next
}

const name = ref('')
const scope = ref<StudyScope>(initialScope())
/** Per-generation provider override; null = use the account default. */
const provider = ref<AiProvider | null>(null)

watch(
  () => props.open,
  (open) => {
    if (open) {
      name.value = ''
      scope.value = initialScope()
      provider.value = null
    }
  },
)

function submit() {
  if (props.submitting) return
  emit('submit', {
    scope: scope.value,
    name: name.value.trim(),
    provider: provider.value,
  })
}

function close() {
  if (props.submitting) return
  emit('close')
}
</script>

<template>
  <AppModal
    v-if="open"
    :title="title"
    :persistent="submitting"
    :hide-close="submitting"
    @close="close"
  >
    <div class="space-y-4">
      <div>
        <label class="mb-1.5 block text-xs font-medium text-ink-muted">
          {{ nameLabel }}
          <span class="text-ink-faint">(optional)</span>
        </label>
        <input
          v-model="name"
          type="text"
          :placeholder="namePlaceholder"
          :disabled="submitting"
          class="w-full rounded-xl border border-line bg-surface-soft px-3 py-2 text-sm text-ink placeholder:text-ink-faint focus:border-accent focus:outline-none disabled:opacity-50"
        />
      </div>

      <ScopePicker
        :subject-id="subjectId"
        :default-document-id="defaultDocumentId"
        :default-folder-id="defaultFolderId"
        v-model:scope="scope"
      />

      <!-- Renders nothing unless the account has 2+ providers. -->
      <ProviderPicker v-model="provider" label="Generate with" :disabled="submitting" />

      <slot name="options" />

      <p v-if="error" class="text-sm text-danger">{{ error }}</p>
    </div>

    <template #footer>
      <button
        type="button"
        class="btn-ghost px-4 py-2.5 text-sm"
        :disabled="submitting"
        @click="close"
      >
        Cancel
      </button>
      <button
        type="button"
        class="btn-primary px-4 py-2.5 text-sm"
        :disabled="submitting"
        @click="submit"
      >
        <AppIcon v-if="submitting" name="spinner" class="h-4 w-4 animate-spin" />
        <AppIcon v-else name="sparkles" class="h-4 w-4" />
        Generate
      </button>
    </template>
  </AppModal>
</template>
