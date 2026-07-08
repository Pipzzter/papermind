<script setup lang="ts">
/**
 * Labelled text input matching the Scholarly Aurora design system.
 * Supports a leading icon and a password-reveal toggle (type="password").
 */
import { ref, computed } from 'vue'
import AppIcon from './AppIcon.vue'

const props = withDefaults(
  defineProps<{
    id: string
    label: string
    modelValue: string
    type?: string
    placeholder?: string
    icon?: string
    autocomplete?: string
    required?: boolean
    disabled?: boolean
    hint?: string
    /**
     * Field-level validation error (e.g. a 422 mapped to this field). When set,
     * the input gets aria-invalid + error styling and this message renders
     * below it, wired via aria-describedby. Omit/empty for the normal state.
     */
    error?: string
  }>(),
  {
    type: 'text',
    placeholder: '',
    icon: undefined,
    autocomplete: undefined,
    required: false,
    disabled: false,
    hint: undefined,
    error: undefined,
  },
)

const emit = defineEmits<{
  (e: 'update:modelValue', value: string): void
}>()

const revealed = ref(false)
const isPassword = computed(() => props.type === 'password')
const effectiveType = computed(() =>
  isPassword.value && revealed.value ? 'text' : props.type,
)

const hasError = computed(() => !!props.error)
/**
 * Points aria-describedby at the error message when present, otherwise the hint
 * (only referencing an id that is actually rendered in the DOM).
 */
const describedBy = computed(() => {
  if (hasError.value) return `${props.id}-error`
  if (props.hint) return `${props.id}-hint`
  return undefined
})

function onInput(e: Event) {
  emit('update:modelValue', (e.target as HTMLInputElement).value)
}
</script>

<template>
  <div>
    <label :for="id" class="mb-1.5 block text-sm font-medium text-ink-soft">
      {{ label }}
      <span v-if="required" class="text-accent-soft" aria-hidden="true">*</span>
    </label>
    <div class="relative">
      <AppIcon
        v-if="icon"
        :name="icon as never"
        class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted"
      />
      <input
        :id="id"
        :type="effectiveType"
        :value="modelValue"
        :placeholder="placeholder"
        :autocomplete="autocomplete"
        :required="required"
        :disabled="disabled"
        :aria-invalid="hasError ? 'true' : undefined"
        :aria-describedby="describedBy"
        class="w-full rounded-xl2 border bg-surface-soft py-2.5 text-sm text-ink shadow-soft transition-colors placeholder:text-ink-faint focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
        :class="[
          icon ? 'pl-9' : 'pl-3.5',
          isPassword ? 'pr-10' : 'pr-3.5',
          hasError
            ? 'border-danger focus:border-danger'
            : 'border-line hover:border-line-strong focus:border-accent',
        ]"
        @input="onInput"
      />
      <button
        v-if="isPassword"
        type="button"
        class="absolute right-2.5 top-1/2 grid h-7 w-7 -translate-y-1/2 place-items-center rounded-md text-ink-muted transition-colors hover:text-ink"
        :aria-label="revealed ? 'Hide password' : 'Show password'"
        tabindex="-1"
        @click="revealed = !revealed"
      >
        <AppIcon :name="revealed ? 'eye-off' : 'eye'" class="h-4 w-4" />
      </button>
    </div>
    <p
      v-if="hasError"
      :id="`${id}-error`"
      class="mt-1.5 flex items-center gap-1 text-xs text-danger"
      role="alert"
    >
      <AppIcon name="alert" class="h-3.5 w-3.5 shrink-0" />
      <span>{{ error }}</span>
    </p>
    <p v-else-if="hint" :id="`${id}-hint`" class="mt-1.5 text-xs text-ink-muted">
      {{ hint }}
    </p>
  </div>
</template>
