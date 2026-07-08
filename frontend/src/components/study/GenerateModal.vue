<script setup lang="ts">
/**
 * Generic "Generate…" modal shell used by all three tabs. Renders a title, an
 * optional-name field, the shared ScopePicker, a slot for per-type options
 * (question count, card count, …), and Generate/Cancel actions. Emits the chosen
 * scope + name on submit; the parent performs the actual create call.
 */
import { ref, watch } from 'vue'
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
  emit('submit', { scope: scope.value, name: name.value.trim() })
}
</script>

<template>
  <transition
    enter-active-class="transition duration-150 ease-out"
    enter-from-class="opacity-0"
    enter-to-class="opacity-100"
    leave-active-class="transition duration-100 ease-in"
    leave-from-class="opacity-100"
    leave-to-class="opacity-0"
  >
    <div
      v-if="open"
      class="fixed inset-0 z-50 grid place-items-center bg-canvas/70 p-4 backdrop-blur-sm"
      @click.self="emit('close')"
    >
      <div class="card w-full max-w-lg p-6 shadow-elevated">
        <div class="mb-4 flex items-center justify-between">
          <h2 class="text-lg font-semibold text-ink">{{ title }}</h2>
          <button
            type="button"
            class="rounded-lg p-1 text-ink-muted transition-colors hover:bg-surface-soft hover:text-ink"
            aria-label="Close"
            @click="emit('close')"
          >
            <AppIcon name="close" class="h-5 w-5" />
          </button>
        </div>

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
              class="w-full rounded-xl border border-line bg-surface-soft px-3 py-2 text-sm text-ink placeholder:text-ink-faint focus:border-accent focus:outline-none"
            />
          </div>

          <ScopePicker :subject-id="subjectId" v-model:scope="scope" />

          <slot name="options" />

          <p v-if="error" class="text-sm text-danger">{{ error }}</p>
        </div>

        <div class="mt-6 flex justify-end gap-2">
          <button type="button" class="btn-ghost px-4 py-2 text-sm" @click="emit('close')">
            Cancel
          </button>
          <button
            type="button"
            class="btn-primary px-4 py-2 text-sm"
            :disabled="submitting"
            @click="submit"
          >
            <AppIcon v-if="submitting" name="spinner" class="h-4 w-4 animate-spin" />
            <AppIcon v-else name="sparkles" class="h-4 w-4" />
            Generate
          </button>
        </div>
      </div>
    </div>
  </transition>
</template>
