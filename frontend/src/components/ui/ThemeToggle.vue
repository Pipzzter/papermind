<script setup lang="ts">
/**
 * ThemeToggle — header icon button that cycles the Paper & Ink theme
 * light -> dark -> system (CONTRACTS C6 / DESIGN §8.6). The glyph reflects the
 * current *preference* (sun / moon / monitor); the accessible name + title
 * announce it and hint the next value. Self-contained inline SVGs (no AppIcon
 * dependency) so the toggle is a drop-in primitive.
 */
import { computed } from 'vue'
import { useTheme, type ThemePref } from '@/composables/useTheme'

const { theme, setTheme } = useTheme()

const ORDER: ThemePref[] = ['light', 'dark', 'system']
const LABELS: Record<ThemePref, string> = {
  light: 'Light',
  dark: 'Dark',
  system: 'System',
}

const next = computed<ThemePref>(() => {
  const i = ORDER.indexOf(theme.value)
  return ORDER[(i + 1) % ORDER.length] ?? 'system'
})

const label = computed(
  () => `Theme: ${LABELS[theme.value]} (switch to ${LABELS[next.value]})`,
)

function cycle() {
  setTheme(next.value)
}
</script>

<template>
  <button
    type="button"
    class="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-line bg-surface-soft text-ink-soft transition-colors hover:border-line-strong hover:bg-surface-hover hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
    :aria-label="label"
    :title="label"
    @click="cycle"
  >
    <!-- Light: sun -->
    <svg
      v-if="theme === 'light'"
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
      v-else-if="theme === 'dark'"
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

    <!-- System: monitor -->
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
      <rect x="3" y="4.5" width="18" height="12" rx="1.5" />
      <path d="M8.5 20h7M12 16.5V20" />
    </svg>
  </button>
</template>
