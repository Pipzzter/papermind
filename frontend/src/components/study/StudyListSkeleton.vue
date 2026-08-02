<script setup lang="ts">
/**
 * Placeholder for one Learn pane while its own list is still in flight.
 *
 * Deliberately sized to the real thing: a header row (blurb + Generate button)
 * and `rows` list cards at the height of a populated `.card` row, so the pane
 * does not jump when the data lands. A zero-height skeleton is worse than no
 * skeleton at all (fixes-v5 §05.2).
 */
withDefaults(defineProps<{ rows?: number }>(), { rows: 3 })
</script>

<template>
  <div aria-hidden="true" data-testid="study-skeleton">
    <div class="mb-4 flex items-center justify-between gap-4">
      <div class="skeleton h-4 w-2/3 max-w-md rounded-lg" />
      <div class="skeleton h-9 w-36 shrink-0 rounded-xl" />
    </div>
    <div class="space-y-2.5">
      <div v-for="i in rows" :key="i" class="skeleton h-[4.5rem] rounded-xl2" />
    </div>
  </div>
</template>
