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
 */
import { ref, watch } from 'vue'
import AppModal from '@/components/ui/AppModal.vue'
import ScopePicker from '@/components/study/ScopePicker.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import type { StudyScope } from '@/types'

const props = defineProps<{
  open: boolean
  title: string
  subjectId: number
  nameLabel: string
  namePlaceholder: string
  submitting?: boolean
  error?: string
}>()

const emit = defineEmits<{
  close: []
  submit: [payload: { scope: StudyScope; name: string }]
}>()

const name = ref('')
const scope = ref<StudyScope>({ subject_id: props.subjectId })

watch(
  () => props.open,
  (open) => {
    if (open) {
      name.value = ''
      scope.value = { subject_id: props.subjectId }
    }
  },
)

function submit() {
  if (props.submitting) return
  emit('submit', { scope: scope.value, name: name.value.trim() })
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

      <ScopePicker :subject-id="subjectId" v-model:scope="scope" />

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
