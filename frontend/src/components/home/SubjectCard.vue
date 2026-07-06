<script setup lang="ts">
import type { Subject } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'

defineProps<{ subject: Subject }>()
</script>

<template>
  <RouterLink
    :to="`/chat/${subject.slug}`"
    class="group relative flex flex-col overflow-hidden rounded-2xl border border-line bg-surface p-5 shadow-soft transition-all duration-200 hover:-translate-y-1 hover:border-accent/45 hover:shadow-glow focus-visible:-translate-y-1 focus-visible:border-accent/60"
  >
    <!-- hover sheen -->
    <span
      class="pointer-events-none absolute -right-12 -top-12 h-28 w-28 rounded-full bg-accent/15 opacity-0 blur-2xl transition-opacity duration-300 group-hover:opacity-100"
      aria-hidden="true"
    />

    <div class="flex items-start justify-between gap-3">
      <span
        class="grid h-11 w-11 place-items-center rounded-xl border border-line bg-surface-strong text-accent-soft transition-colors group-hover:border-accent/40 group-hover:text-accent"
      >
        <AppIcon name="book" class="h-5 w-5" />
      </span>
      <span
        class="translate-x-1 text-ink-faint opacity-0 transition-all duration-200 group-hover:translate-x-0 group-hover:text-accent group-hover:opacity-100"
      >
        <AppIcon name="arrow-right" class="h-5 w-5" />
      </span>
    </div>

    <h4 class="mt-4 font-semibold text-ink transition-colors group-hover:text-white">
      {{ subject.name }}
    </h4>
    <p v-if="subject.description" class="mt-1 line-clamp-2 text-sm text-ink-muted">
      {{ subject.description }}
    </p>

    <div class="mt-4 flex items-center gap-1.5 text-xs text-ink-muted">
      <AppIcon name="document" class="h-3.5 w-3.5" />
      <span>{{ subject.document_count }} document{{ subject.document_count === 1 ? '' : 's' }}</span>
    </div>
  </RouterLink>
</template>
