<script setup lang="ts">
/**
 * Inline alert banner for surfacing API errors / success messages.
 */
import AppIcon from './AppIcon.vue'

withDefaults(
  defineProps<{
    variant?: 'error' | 'success' | 'info'
    message: string
  }>(),
  { variant: 'error' },
)
</script>

<template>
  <div
    class="flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-sm"
    :class="{
      'border-danger/40 bg-danger/10 text-danger': variant === 'error',
      'border-success/40 bg-success/10 text-success': variant === 'success',
      'border-accent/40 bg-accent/10 text-accent-ink': variant === 'info',
    }"
    role="alert"
  >
    <AppIcon
      :name="variant === 'success' ? 'check' : variant === 'info' ? 'sparkles' : 'alert'"
      class="mt-0.5 h-4 w-4 shrink-0"
    />
    <span class="min-w-0 flex-1">{{ message }}</span>
  </div>
</template>
