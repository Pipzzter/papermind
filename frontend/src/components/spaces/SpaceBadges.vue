<script setup lang="ts">
/**
 * SpaceBadges — the pill row describing a space (plan 03 §4).
 *
 * Visibility is always shown (Public accent / Private muted); the caller's
 * relation is shown when they have one; "Joined {when}" is opt-in because it is
 * only meaningful on Home, where the list can be sorted by join time.
 *
 * Uses the shared `.badge` / `.badge-accent` / `.badge-muted` component classes
 * from assets/main.css — do not restyle them locally.
 */
import { computed } from 'vue'
import type { Subject } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import { relativeTime } from '@/components/space/time'

const props = withDefaults(
  defineProps<{
    space: Subject
    /** Render a "Joined {relative}" pill when the space carries a `joined_at`. */
    showJoined?: boolean
  }>(),
  { showJoined: false },
)

const isPublic = computed(() => props.space.is_global)
/** 'owner' | 'member' get a pill; 'none' (a discovery row) gets nothing. */
const relation = computed(() => props.space.relation)
const joinedLabel = computed(() =>
  props.showJoined && props.space.joined_at ? relativeTime(props.space.joined_at) : '',
)
</script>

<template>
  <span class="flex flex-wrap items-center gap-1.5">
    <span :class="['badge', isPublic ? 'badge-accent' : 'badge-muted']">
      <AppIcon :name="isPublic ? 'globe' : 'lock'" class="h-3 w-3" />
      {{ isPublic ? 'Public' : 'Private' }}
    </span>

    <span v-if="relation === 'owner'" class="badge badge-muted">Owner</span>
    <span v-else-if="relation === 'member'" class="badge badge-muted">Member</span>

    <span v-if="joinedLabel" class="badge badge-muted">Joined {{ joinedLabel }}</span>
  </span>
</template>
