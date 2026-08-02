<script setup lang="ts">
/**
 * ThemeToggle — header icon button that flips the Paper & Ink theme between
 * light and dark (v4 ORCHESTRATOR C6 — the "System" option is gone). The glyph
 * shows the CURRENT theme (sun in light, moon in dark); `aria-pressed` marks
 * dark as the "on" state and the accessible name/tooltip announce the action.
 * Self-contained inline SVGs (no AppIcon dependency) so it stays a drop-in
 * primitive.
 */
import { computed } from 'vue'
import { useTheme } from '@/composables/useTheme'

const { theme, setTheme } = useTheme()

const isDark = computed(() => theme.value === 'dark')
const label = computed(() => (isDark.value ? 'Switch to light' : 'Switch to dark'))

function toggle() {
  setTheme(isDark.value ? 'light' : 'dark')
}
</script>

<template>
  <button
    type="button"
    class="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-line bg-surface-soft text-ink-soft transition-colors hover:border-line-strong hover:bg-surface-hover hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
    :aria-label="label"
    :aria-pressed="isDark"
    :title="label"
    @click="toggle"
  >
    <!-- Light: sun -->
    <svg
      v-if="!isDark"
      class="h-[1.15rem] w-[1.15rem]"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="1.75"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <circle cx="12" cy="12" r="4" />
      <path
        d="M12 2.5v2M12 19.5v2M4.6 4.6l1.4 1.4M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4"
      />
    </svg>

    <!-- Dark: moon -->
    <svg
      v-else
      class="h-[1.15rem] w-[1.15rem]"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="1.75"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z" />
    </svg>
  </button>
</template>
