<script setup lang="ts">
/**
 * Accessible modal dialog shell (Scholarly Aurora theme).
 *
 * Provides the behaviours every dialog in the app needs, in ONE place:
 *  - `role="dialog"` + `aria-modal="true"` (+ optional aria-labelledby via slot),
 *  - focus is moved into the dialog on open and RESTORED to the previously-focused
 *    element on close,
 *  - a focus trap keeps Tab / Shift+Tab cycling within the dialog,
 *  - Esc closes (unless `persistent`), backdrop click closes (unless `persistent`),
 *  - body scroll is locked while open.
 *
 * Emits `close` for every dismissal path; the parent owns the `v-if`/visibility.
 * Slots: default (body), `header` (optional; falls back to `title`), `footer`.
 */
import { ref, onMounted, onBeforeUnmount, nextTick, useId } from 'vue'
import AppIcon from './AppIcon.vue'

const props = withDefaults(
  defineProps<{
    /** Optional plain-text title (rendered when no `header` slot is supplied). */
    title?: string
    /** Optional supporting description under the title. */
    description?: string
    /** When true, Esc + backdrop clicks do NOT close (e.g. during a destructive submit). */
    persistent?: boolean
    /** Max-width utility class for the dialog card. */
    maxWidthClass?: string
    /** Hide the default × close button in the header. */
    hideClose?: boolean
  }>(),
  {
    title: '',
    description: '',
    persistent: false,
    maxWidthClass: 'max-w-lg',
    hideClose: false,
  },
)

const emit = defineEmits<{ (e: 'close'): void }>()

const dialogRef = ref<HTMLElement | null>(null)
const titleId = `modal-title-${useId()}`

// Element focused before the modal opened, so we can restore focus on close.
let previouslyFocused: HTMLElement | null = null

function requestClose() {
  if (props.persistent) return
  emit('close')
}

function onBackdrop() {
  requestClose()
}

/** Every tabbable element currently inside the dialog. */
function focusable(): HTMLElement[] {
  if (!dialogRef.value) return []
  const selector = [
    'a[href]',
    'button:not([disabled])',
    'textarea:not([disabled])',
    'input:not([disabled])',
    'select:not([disabled])',
    '[tabindex]:not([tabindex="-1"])',
  ].join(',')
  return Array.from(dialogRef.value.querySelectorAll<HTMLElement>(selector)).filter((el) => {
    if (el.hasAttribute('hidden') || el.getAttribute('aria-hidden') === 'true') return false
    // Skip elements hidden via display:none (guard for jsdom where
    // getComputedStyle may be undefined — treat as visible there).
    const style = typeof window.getComputedStyle === 'function' ? window.getComputedStyle(el) : null
    if (style && (style.display === 'none' || style.visibility === 'hidden')) return false
    return true
  })
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    e.stopPropagation()
    requestClose()
    return
  }
  if (e.key !== 'Tab') return
  // Focus trap: keep Tab within the dialog.
  const items = focusable()
  if (items.length === 0) {
    e.preventDefault()
    dialogRef.value?.focus()
    return
  }
  const first = items[0]!
  const last = items[items.length - 1]!
  const active = document.activeElement as HTMLElement | null
  if (e.shiftKey && (active === first || active === dialogRef.value)) {
    e.preventDefault()
    last.focus()
  } else if (!e.shiftKey && active === last) {
    e.preventDefault()
    first.focus()
  }
}

onMounted(async () => {
  previouslyFocused = document.activeElement as HTMLElement | null
  document.addEventListener('keydown', onKeydown, true)
  // Lock body scroll while the dialog is open.
  document.body.style.overflow = 'hidden'
  await nextTick()
  // Focus the first focusable element, else the dialog container.
  const items = focusable()
  ;(items[0] ?? dialogRef.value)?.focus()
})

onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKeydown, true)
  document.body.style.overflow = ''
  // Restore focus to whatever had it before the dialog opened.
  previouslyFocused?.focus?.()
})
</script>

<template>
  <div class="fixed inset-0 z-50 flex items-center justify-center p-4">
    <!-- Backdrop -->
    <div
      class="absolute inset-0 animate-fade-in bg-canvas/80 backdrop-blur-sm"
      @click="onBackdrop"
    />

    <!-- Dialog -->
    <div
      ref="dialogRef"
      class="card relative w-full animate-fade-up p-6 shadow-elevated sm:p-7"
      :class="maxWidthClass"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="title || $slots.header ? titleId : undefined"
      tabindex="-1"
    >
      <!-- Header -->
      <div v-if="$slots.header || title" class="mb-5 flex items-start justify-between gap-4">
        <div class="min-w-0">
          <slot name="header">
            <h2 :id="titleId" class="text-lg font-semibold text-ink">{{ title }}</h2>
            <p v-if="description" class="mt-1 text-sm text-ink-muted">{{ description }}</p>
          </slot>
        </div>
        <button
          v-if="!hideClose"
          type="button"
          class="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-ink-muted transition-colors hover:bg-surface-soft hover:text-ink"
          aria-label="Close dialog"
          @click="requestClose"
        >
          <AppIcon name="close" class="h-4 w-4" />
        </button>
      </div>

      <!-- Body -->
      <slot />

      <!-- Footer -->
      <div v-if="$slots.footer" class="mt-6 flex justify-end gap-2.5">
        <slot name="footer" />
      </div>
    </div>
  </div>
</template>
