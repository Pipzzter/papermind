<script setup lang="ts">
/**
 * Public-profile space card — the grid under "their public spaces" on
 * `/u/:username`.
 *
 * Was `components/home/LibrarySubjectCard.vue`, the card the old Knowledge
 * Library grouped into private / public / community. v4 turned that page into
 * Discover, which renders the shared `components/spaces/SpaceRow.vue` instead,
 * so the card moved next to its only remaining consumer. Section-specific
 * buttons still arrive through the `#actions` slot (the profile passes none).
 *
 * The whole card is a link that opens the space's Space page
 * (`/space/:owner/:subjectSlug`, v3 S4) using a
 * "stretched link" overlay: an absolutely-positioned <RouterLink> (z-1) covers
 * the card, while the action buttons sit in a layer above it (z-2) so they stay
 * independently clickable and don't trigger navigation.
 *
 * Terminology: user-facing this is a "Space" (DECISIONS D1); the prop type stays
 * `Subject`.
 */
import { computed } from 'vue'
import type { Subject } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'

const props = withDefaults(
  defineProps<{
    subject: Subject
    /** Visibility badge to show: 'private' or 'public'. */
    badge?: 'private' | 'public'
  }>(),
  { badge: 'public' },
)

// Route that opens this space's Space page via the owner-scoped URL
// (/space/<owner>/<slug>, v3 S4). If the owner has no handle (rare: owner
// deleted), fall back to bare chat — the space can still be picked there.
const openTo = computed(() =>
  props.subject.owner_username
    ? {
        name: 'space',
        params: { owner: props.subject.owner_username, subjectSlug: props.subject.slug },
      }
    : { name: 'chat' },
)
</script>

<template>
  <article
    class="group relative flex flex-col overflow-hidden rounded-2xl border border-line bg-surface p-5 shadow-soft transition duration-150 hover:-translate-y-0.5 hover:border-line-strong hover:shadow-elevated motion-reduce:transition-none motion-reduce:hover:translate-y-0"
  >
    <!-- Stretched link: makes the whole card open the space. Sits above the
         static content but below the action layer (z-2). -->
    <RouterLink
      :to="openTo"
      class="absolute inset-0 z-[1] rounded-2xl focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
      :aria-label="`Open ${subject.name}`"
    />

    <div class="flex items-start justify-between gap-3">
      <span class="grid h-11 w-11 place-items-center rounded-xl bg-accent/12 text-accent-ink">
        <AppIcon name="book" class="h-5 w-5" />
      </span>
      <span
        v-if="badge === 'private'"
        class="inline-flex items-center gap-1 rounded-full border border-line bg-surface-soft px-2.5 py-1 text-[0.7rem] font-medium text-ink-soft"
        title="Only visible to you and members you add"
      >
        <AppIcon name="lock" class="h-3 w-3" />
        Private
      </span>
      <span
        v-else
        class="inline-flex items-center gap-1 rounded-full border border-accent/30 bg-accent/10 px-2.5 py-1 text-[0.7rem] font-medium text-accent-ink"
        title="Discoverable by the community"
      >
        <AppIcon name="globe" class="h-3 w-3" />
        Public
      </span>
    </div>

    <!-- Title + "open" affordance (arrow slides in on hover). -->
    <div class="mt-4 flex items-center gap-1.5">
      <h3
        class="min-w-0 truncate font-display font-semibold text-ink transition-colors group-hover:text-accent-ink"
      >
        {{ subject.name }}
      </h3>
      <AppIcon
        name="arrow-right"
        class="h-4 w-4 shrink-0 -translate-x-1 text-accent-ink opacity-0 transition-all group-hover:translate-x-0 group-hover:opacity-100"
      />
    </div>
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

    <!-- Section-specific action(s). Layered above the stretched link (z-2) and
         stops click propagation so pressing a button never opens the space. -->
    <div class="relative z-[2] mt-5 flex items-center gap-2 border-t border-line pt-4" @click.stop>
      <slot name="actions" />
    </div>
  </article>
</template>
