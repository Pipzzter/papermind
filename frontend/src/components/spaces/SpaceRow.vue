<script setup lang="ts">
/**
 * SpaceRow — the ONE space row, used verbatim by Home and Discover
 * (ORCHESTRATOR C5 — this prop/emit surface is frozen).
 *
 *   [monogram]  Name · @owner            [badges]        [members]  [actions]
 *               description (truncated to one line)
 *               N materials · M members · updated {relative}
 *
 * A row, not a card: full-bleed `.row-card`, no per-item shadow, so a list of
 * twenty reads as a list instead of twenty floating boxes (that was the "pile of
 * pages" complaint). The row itself is NOT a button — the name link is the
 * single primary target and the row lights up on `focus-within`, so keyboard
 * users get the same affordance as the mouse hover without a nested-interactive
 * accessibility trap.
 *
 * `variant`:
 *   'mine'     (default) — trailing `#actions` slot; the parent supplies
 *                          Open / Chat / Learn.
 *   'discover' — GitHub-repo feel: the owner handle is promoted next to the
 *                name, and the trailing control is Join (or Leave when the
 *                caller turns out to already be a member).
 */
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import type { Subject } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import MemberStack from './MemberStack.vue'
import SpaceBadges from './SpaceBadges.vue'
import { relativeTime } from '@/components/space/time'

const props = withDefaults(
  defineProps<{
    space: Subject
    variant?: 'mine' | 'discover'
    /** Disables the join/leave control and swaps its icon for a spinner. */
    busy?: boolean
  }>(),
  { variant: 'mine', busy: false },
)

const emit = defineEmits<{
  open: [Subject]
  join: [Subject]
  leave: [Subject]
}>()

const isDiscover = computed(() => props.variant === 'discover')

/** Only link when we can build a real owner-scoped URL — never a dead link. */
const ownerHandle = computed(() => props.space.owner_username)
const to = computed(() =>
  ownerHandle.value
    ? {
        name: 'space',
        params: { owner: ownerHandle.value, subjectSlug: props.space.slug },
      }
    : null,
)

const monogram = computed(() => {
  const src = props.space.name.trim()
  return src ? src.charAt(0).toUpperCase() : '#'
})

const updatedLabel = computed(() => relativeTime(props.space.last_activity_at))

const materialsLabel = computed(
  () => `${props.space.document_count} material${props.space.document_count === 1 ? '' : 's'}`,
)
const membersLabel = computed(
  () => `${props.space.member_count} member${props.space.member_count === 1 ? '' : 's'}`,
)

/** Discovery rows offer Join only to strangers; members get Leave, owners nothing. */
const canJoin = computed(() => isDiscover.value && props.space.relation === 'none')
const canLeave = computed(() => isDiscover.value && props.space.relation === 'member')
</script>

<template>
  <!-- `.row-card` already carries the hover + focus-within treatment (main.css). -->
  <div class="row-card group flex items-start gap-3 px-4 py-3.5">
    <!-- Monogram tile: cheap, stable identity for a space with no image. -->
    <span
      class="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-xl2 accent-gradient text-sm font-semibold text-on-accent"
      aria-hidden="true"
    >
      {{ monogram }}
    </span>

    <div class="min-w-0 flex-1">
      <!-- Title line: name (primary target) + owner + badges -->
      <div class="flex flex-wrap items-center gap-x-2 gap-y-1">
        <component
          :is="to ? RouterLink : 'span'"
          v-bind="to ? { to } : {}"
          class="min-w-0 truncate text-[0.9375rem] font-semibold text-ink"
          :class="to ? 'rounded-md hover:text-accent-ink' : ''"
          @click="emit('open', space)"
        >
          {{ space.name }}
        </component>

        <span
          v-if="ownerHandle"
          class="truncate text-xs text-ink-muted"
          :class="isDiscover ? 'font-medium text-ink-soft' : ''"
        >
          @{{ ownerHandle }}
        </span>

        <SpaceBadges :space="space" :show-joined="!isDiscover" />
      </div>

      <p v-if="space.description" class="mt-1 truncate text-sm text-ink-muted">
        {{ space.description }}
      </p>

      <p class="mt-1 flex flex-wrap items-center gap-x-1.5 text-xs text-ink-faint">
        <span>{{ materialsLabel }}</span>
        <span aria-hidden="true">·</span>
        <span>{{ membersLabel }}</span>
        <template v-if="updatedLabel">
          <span aria-hidden="true">·</span>
          <span>updated {{ updatedLabel }}</span>
        </template>
      </p>
    </div>

    <!-- Trailing rail: member faces then the actions for this variant. -->
    <div class="flex shrink-0 items-center gap-3 self-center">
      <MemberStack
        v-if="space.members.length"
        :members="space.members"
        :total="space.member_count"
        size="sm"
        class="hidden sm:flex"
      />

      <button
        v-if="canJoin"
        type="button"
        class="btn-outline px-3 py-1.5 text-sm"
        :disabled="busy"
        @click="emit('join', space)"
      >
        <AppIcon
          :name="busy ? 'spinner' : 'plus'"
          class="h-4 w-4"
          :class="busy ? 'animate-spin' : ''"
        />
        Join
      </button>
      <button
        v-else-if="canLeave"
        type="button"
        class="btn-ghost px-3 py-1.5 text-sm"
        :disabled="busy"
        @click="emit('leave', space)"
      >
        <AppIcon
          :name="busy ? 'spinner' : 'check'"
          class="h-4 w-4"
          :class="busy ? 'animate-spin' : ''"
        />
        Joined
      </button>

      <slot v-if="!isDiscover" name="actions" :space="space" />
    </div>
  </div>
</template>
