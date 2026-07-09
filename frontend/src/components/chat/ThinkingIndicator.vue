<script setup lang="ts">
/**
 * Animated "thinking" indicator: an assistant avatar plus three bobbing dots.
 * Pure CSS animation (staggered) — no JS timers.
 */
</script>

<template>
  <div class="flex items-end gap-3" role="status" aria-live="polite">
    <span class="sr-only">Assistant is thinking</span>
    <span
      class="grid h-8 w-8 shrink-0 place-items-center rounded-full accent-gradient text-white shadow-soft ring-1 ring-white/10"
      aria-hidden="true"
    >
      <svg
        viewBox="0 0 24 24"
        class="h-4 w-4"
        fill="none"
        stroke="currentColor"
        stroke-width="1.75"
        stroke-linecap="round"
        stroke-linejoin="round"
      >
        <path d="M12 3.5 13.6 9 19 10.6 13.6 12.2 12 17.7 10.4 12.2 5 10.6 10.4 9z" />
      </svg>
    </span>
    <div
      class="flex items-center gap-1.5 rounded-2xl rounded-bl-md border border-line bg-surface-soft px-4 py-3.5 shadow-soft"
    >
      <span class="dot" />
      <span class="dot" />
      <span class="dot" />
    </div>
  </div>
</template>

<style scoped>
.dot {
  width: 0.5rem;
  height: 0.5rem;
  border-radius: 9999px;
  background: linear-gradient(120deg, var(--color-accent), var(--color-amber));
  animation: var(--animate-bob);
}
.dot:nth-child(2) {
  animation-delay: 0.16s;
}
.dot:nth-child(3) {
  animation-delay: 0.32s;
}
</style>
