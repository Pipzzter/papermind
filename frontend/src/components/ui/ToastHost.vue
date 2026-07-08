<script setup lang="ts">
/**
 * ToastHost — renders the live toast queue (CONTRACTS C7). Mounted ONCE in
 * App.vue. Stacks toasts top-right, animates enter/leave, and announces them to
 * assistive tech via an aria-live="polite" region. Each toast has a manual
 * close button in addition to its auto-dismiss timer (see useToast).
 */
import { toastQueue, useToast, type ToastVariant } from '@/composables/useToast'
import AppIcon from './AppIcon.vue'

const { dismiss } = useToast()

const ICONS: Record<ToastVariant, string> = {
  success: 'check',
  error: 'alert',
  info: 'sparkles',
}

const ACCENTS: Record<ToastVariant, string> = {
  success: 'text-success',
  error: 'text-danger',
  info: 'text-accent-soft',
}
</script>

<template>
  <div
    class="pointer-events-none fixed inset-x-0 top-4 z-[100] flex flex-col items-end gap-2 px-4 sm:px-6"
    role="status"
    aria-live="polite"
    aria-atomic="false"
  >
    <TransitionGroup
      enter-active-class="transition duration-200 ease-out"
      enter-from-class="translate-x-4 opacity-0"
      enter-to-class="translate-x-0 opacity-100"
      leave-active-class="transition duration-150 ease-in absolute"
      leave-from-class="translate-x-0 opacity-100"
      leave-to-class="translate-x-4 opacity-0"
      move-class="transition-transform duration-200"
    >
      <div
        v-for="toast in toastQueue"
        :key="toast.id"
        class="pointer-events-auto flex w-full max-w-sm items-start gap-3 rounded-xl2 border border-line bg-surface-strong/95 px-4 py-3 shadow-elevated backdrop-blur-md"
      >
        <AppIcon
          :name="(ICONS[toast.variant] as never)"
          class="mt-0.5 h-4 w-4 shrink-0"
          :class="ACCENTS[toast.variant]"
        />
        <span class="min-w-0 flex-1 text-sm text-ink">{{ toast.message }}</span>
        <button
          type="button"
          class="-mr-1 -mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-md text-ink-muted transition-colors hover:bg-surface-soft hover:text-ink"
          aria-label="Dismiss notification"
          @click="dismiss(toast.id)"
        >
          <AppIcon name="close" class="h-3.5 w-3.5" />
        </button>
      </div>
    </TransitionGroup>
  </div>
</template>
