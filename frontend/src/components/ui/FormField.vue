<script setup lang="ts">
/**
 * Labelled text input — the ONE input primitive (DESIGN §5/§9).
 * Supports a leading icon, a password-reveal toggle (type="password"), a
 * read-only display mode and a `#trailing` slot for a custom trailing control
 * (e.g. the account page's lazy "reveal my API key" eye toggle).
 */
import { ref, computed, useSlots } from 'vue'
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
    /** Render the value but don't let the user edit it (masked/revealed keys). */
    readonly?: boolean
    /** Render the value in the mono face (API keys, tokens, ids). */
    mono?: boolean
    /** Overrides the visible <label> for assistive tech (e.g. a masked value). */
    ariaLabel?: string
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
    readonly: false,
    mono: false,
    ariaLabel: undefined,
    error: undefined,
  },
)

const emit = defineEmits<{
  (e: 'update:modelValue', value: string): void
}>()

const slots = useSlots()

const revealed = ref(false)
const isPassword = computed(() => props.type === 'password')
const effectiveType = computed(() =>
  isPassword.value && revealed.value ? 'text' : props.type,
)
/** A caller-supplied trailing control takes the same slot as the eye toggle. */
const hasTrailing = computed(() => !!slots.trailing)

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
        :readonly="readonly"
        :aria-label="ariaLabel"
        :aria-invalid="hasError ? 'true' : undefined"
        :aria-describedby="describedBy"
        class="w-full rounded-xl2 border bg-surface py-2.5 text-sm text-ink shadow-soft transition-colors placeholder:text-ink-faint focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
        :class="[
          icon ? 'pl-9' : 'pl-3.5',
          isPassword || hasTrailing ? 'pr-10' : 'pr-3.5',
          mono ? 'font-mono' : '',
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
      <!-- Custom trailing control (only when no built-in password toggle). -->
      <div
        v-else-if="hasTrailing"
        class="absolute right-2.5 top-1/2 -translate-y-1/2"
      >
        <slot name="trailing" />
      </div>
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
