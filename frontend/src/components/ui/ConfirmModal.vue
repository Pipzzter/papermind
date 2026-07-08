<script setup lang="ts">
/**
 * Styled confirm dialog built on <AppModal> — replaces every `window.confirm`.
 *
 * Two modes:
 *  - Standard: a message + Cancel / Confirm buttons.
 *  - Type-to-confirm (`confirmPhrase`): the confirm button stays disabled until
 *    the user types the exact phrase (used for irreversible actions like
 *    deleting a subject, which cascades its documents + chats).
 *
 * The parent keeps this mounted only while confirming and listens for `confirm`
 * / `cancel`. Pass `loading` to show a spinner + lock the dialog during the
 * async action (it becomes persistent so a stray Esc/backdrop click can't cancel
 * mid-flight).
 */
import { ref, computed } from 'vue'
import AppModal from './AppModal.vue'
import AppIcon from './AppIcon.vue'

const props = withDefaults(
  defineProps<{
    title: string
    message?: string
    /** Confirm button label. */
    confirmLabel?: string
    cancelLabel?: string
    /** Red/destructive styling for the confirm button. */
    danger?: boolean
    /** When set, require the user to type this exact string to enable confirm. */
    confirmPhrase?: string
    /** Show spinner + disable everything while the action runs. */
    loading?: boolean
    /** Non-blocking error surfaced inside the dialog (e.g. the action failed). */
    error?: string
  }>(),
  {
    message: '',
    confirmLabel: 'Confirm',
    cancelLabel: 'Cancel',
    danger: false,
    confirmPhrase: undefined,
    loading: false,
    error: '',
  },
)

const emit = defineEmits<{
  (e: 'confirm'): void
  (e: 'cancel'): void
}>()

const typed = ref('')

const canConfirm = computed(() => {
  if (props.loading) return false
  if (props.confirmPhrase) return typed.value.trim() === props.confirmPhrase
  return true
})

function onConfirm() {
  if (!canConfirm.value) return
  emit('confirm')
}

function onCancel() {
  if (props.loading) return
  emit('cancel')
}
</script>

<template>
  <AppModal
    :title="title"
    max-width-class="max-w-md"
    :persistent="loading"
    :hide-close="loading"
    @close="onCancel"
  >
    <div class="space-y-3">
      <p v-if="message" class="text-sm leading-relaxed text-ink-soft">{{ message }}</p>

      <!-- Type-to-confirm field for destructive actions -->
      <div v-if="confirmPhrase" class="space-y-1.5">
        <label class="block text-xs text-ink-muted">
          Type
          <span class="font-semibold text-ink">{{ confirmPhrase }}</span>
          to confirm
        </label>
        <input
          v-model="typed"
          type="text"
          :disabled="loading"
          autocomplete="off"
          class="w-full rounded-xl border border-line bg-surface-soft px-3 py-2 text-sm text-ink shadow-soft transition-colors placeholder:text-ink-faint hover:border-line-strong focus:border-danger focus:outline-none disabled:opacity-50"
          :placeholder="confirmPhrase"
          @keydown.enter.prevent="onConfirm"
        />
      </div>

      <div
        v-if="error"
        class="flex items-start gap-2 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-xs text-danger"
      >
        <AppIcon name="alert" class="mt-0.5 h-3.5 w-3.5 shrink-0" />
        <span class="min-w-0 flex-1">{{ error }}</span>
      </div>
    </div>

    <template #footer>
      <button
        type="button"
        class="btn-ghost px-4 py-2.5 text-sm"
        :disabled="loading"
        @click="onCancel"
      >
        {{ cancelLabel }}
      </button>
      <button
        type="button"
        class="px-4 py-2.5 text-sm"
        :class="danger ? 'btn-danger' : 'btn-primary'"
        :disabled="!canConfirm"
        @click="onConfirm"
      >
        <AppIcon v-if="loading" name="spinner" class="h-4 w-4 animate-spin" />
        <span>{{ loading ? 'Working…' : confirmLabel }}</span>
      </button>
    </template>
  </AppModal>
</template>
