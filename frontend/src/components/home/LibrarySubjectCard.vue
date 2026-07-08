<script setup lang="ts">
/**
 * Subject card for the Knowledge Library sections. Replaces three near-identical
 * ~70-line <article> blocks that previously lived inline in LibraryPage.
 *
 * Shows the subject's icon, a visibility badge (private/public), name,
 * description and its document/member counts. The action area (Make public /
 * Make private / Add / Remove) differs per section, so it's a `#actions` slot.
 */
import type { Subject } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'

withDefaults(
  defineProps<{
    subject: Subject
    /** Visibility badge to show: 'private' or 'public'. */
    badge?: 'private' | 'public'
  }>(),
  { badge: 'public' },
)
</script>

<template>
  <article
    class="group relative flex flex-col overflow-hidden rounded-2xl border border-line bg-surface p-5 shadow-soft transition-colors hover:border-accent/45"
  >
    <div class="flex items-start justify-between gap-3">
      <span
        class="grid h-11 w-11 place-items-center rounded-xl border border-line bg-surface-strong text-accent-soft"
      >
        <AppIcon name="book" class="h-5 w-5" />
      </span>
      <span
        v-if="badge === 'private'"
        class="inline-flex items-center gap-1 rounded-full border border-line bg-surface-soft px-2.5 py-1 text-[0.7rem] font-medium text-ink-soft"
        title="Only visible to you"
      >
        <AppIcon name="lock" class="h-3 w-3" />
        Private
      </span>
      <span
        v-else
        class="inline-flex items-center gap-1 rounded-full border border-accent/30 bg-accent/10 px-2.5 py-1 text-[0.7rem] font-medium text-accent-ink"
        title="Visible to everyone"
      >
        <AppIcon name="globe" class="h-3 w-3" />
        Public
      </span>
    </div>

    <h3 class="mt-4 font-semibold text-ink">{{ subject.name }}</h3>
    <p v-if="subject.description" class="mt-2 line-clamp-2 text-sm text-ink-muted">
      {{ subject.description }}
    </p>

    <div class="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-ink-muted">
      <span class="inline-flex items-center gap-1.5">
        <AppIcon name="document" class="h-3.5 w-3.5" />
        {{ subject.document_count }} document{{ subject.document_count === 1 ? '' : 's' }}
      </span>
      <span class="inline-flex items-center gap-1.5">
        <AppIcon name="users" class="h-3.5 w-3.5" />
        {{ subject.member_count }} member{{ subject.member_count === 1 ? '' : 's' }}
      </span>
    </div>

    <!-- Section-specific action(s) -->
    <div class="mt-5 flex items-center gap-2 border-t border-line pt-4">
      <slot name="actions" />
    </div>
  </article>
</template>
