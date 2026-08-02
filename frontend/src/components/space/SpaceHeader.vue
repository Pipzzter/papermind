<script setup lang="ts">
/**
 * SpaceHeader — the workbench's own title bar (refactor-v4 · 06-space-workbench).
 *
 * The page lives under the ONE global `<AppHeader>` now, so this is a compact
 * in-page bar, not a page header: space name, `@owner`, the shared
 * `SpaceBadges` pill row (visibility + relation), a `MemberStack` fed straight
 * off `subject.members` (ORCHESTRATOR C3 — no extra request), then the actions.
 *
 * The trailing action cluster is role-dependent (fixes-v5 #7):
 *
 *   owner            Chat · Upload · Invite · ⚙ Settings   (delete lives in the
 *                                                           settings danger zone)
 *   member           Chat · Upload · Leave space
 *   public browser   Chat · Add to library
 *
 * **Leave space** is a plain labelled button, not an overflow-menu item, and not
 * only on Discover: the user asked for it precisely because they could not find
 * it from inside the space. The old "Study" button is gone — Learn is a tab in
 * the right pane now (`?tab=learn`).
 *
 * Roles come from the resolved per-caller Subject: `is_owner`; a "member" is the
 * owner OR an explicit member (`is_subscribed`); a "community viewer" is a
 * non-member on a public space. The owner cannot leave (the backend 400s), so
 * Leave renders for members who are not the owner.
 */
import { computed } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import AppIcon from '@/components/ui/AppIcon.vue'
import MemberStack from '@/components/spaces/MemberStack.vue'
import SpaceBadges from '@/components/spaces/SpaceBadges.vue'
import type { Subject } from '@/types'

const props = defineProps<{
  subject: Subject
  /** Owner handle used to build the owner-scoped chat URL (route owner fallback). */
  ownerHandle: string | null
  /** True while a subscribe request is in flight. */
  subscribing?: boolean
  /** True while a leave request is in flight. */
  leaving?: boolean
}>()

const emit = defineEmits<{
  (e: 'upload'): void
  (e: 'invite'): void
  (e: 'settings'): void
  (e: 'subscribe'): void
  (e: 'leave'): void
}>()

const isOwner = computed(() => props.subject.is_owner)
/** Owner or an explicit member (can upload). */
const isMember = computed(() => props.subject.is_owner || !!props.subject.is_subscribed)
/** A non-member viewing a public space — may add it to their library. */
const isCommunityViewer = computed(() => props.subject.is_global && !isMember.value)
/** Only a joined non-owner can leave; the owner deletes instead. */
const canLeave = computed(() => !isOwner.value && !!props.subject.is_subscribed)

const chatTo = computed<RouteLocationRaw>(() =>
  props.ownerHandle
    ? { name: 'chat-subject', params: { owner: props.ownerHandle, subjectSlug: props.subject.slug } }
    : { name: 'chat' },
)

const docCount = computed(() => props.subject.document_count)
const memberCount = computed(() => props.subject.member_count)
</script>

<template>
  <header
    class="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-2 border-b border-line bg-surface px-3 py-2.5 sm:px-4"
  >
    <!-- Identity -->
    <div class="flex min-w-0 flex-1 items-center gap-3">
      <span
        class="hidden h-10 w-10 shrink-0 place-items-center rounded-xl2 bg-accent/12 text-accent-ink sm:grid"
        aria-hidden="true"
      >
        <AppIcon name="book" class="h-5 w-5" />
      </span>

      <div class="min-w-0">
        <div class="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
          <h1 class="truncate font-display text-lg font-semibold text-ink sm:text-xl">
            {{ subject.name }}
          </h1>
          <SpaceBadges :space="subject" />
        </div>

        <div class="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-ink-muted">
          <RouterLink
            v-if="ownerHandle"
            :to="`/u/${ownerHandle}`"
            class="truncate font-medium transition-colors hover:text-accent-ink"
          >
            @{{ ownerHandle }}
          </RouterLink>
          <span v-if="ownerHandle" aria-hidden="true">·</span>
          <span>{{ docCount }} material{{ docCount === 1 ? '' : 's' }}</span>
          <span aria-hidden="true">·</span>
          <span>{{ memberCount }} member{{ memberCount === 1 ? '' : 's' }}</span>
        </div>
      </div>
    </div>

    <MemberStack
      v-if="subject.members.length"
      class="hidden md:flex"
      :members="subject.members"
      :total="subject.member_count"
      size="sm"
      :max="4"
    />

    <!-- Actions -->
    <div class="flex shrink-0 flex-wrap items-center gap-1.5">
      <button
        v-if="isCommunityViewer"
        type="button"
        class="btn-outline px-3 py-2 text-sm"
        :disabled="subscribing"
        @click="emit('subscribe')"
      >
        <AppIcon
          :name="subscribing ? 'spinner' : 'plus'"
          class="h-4 w-4"
          :class="subscribing ? 'animate-spin' : ''"
        />
        Add to library
      </button>

      <RouterLink :to="chatTo" class="btn-primary px-3 py-2 text-sm">
        <AppIcon name="chat" class="h-4 w-4" />
        Chat
      </RouterLink>

      <button
        v-if="isMember"
        type="button"
        class="btn-ghost px-3 py-2 text-sm"
        @click="emit('upload')"
      >
        <AppIcon name="upload" class="h-4 w-4" />
        <span class="hidden sm:inline">Upload</span>
      </button>

      <button
        v-if="isOwner"
        type="button"
        class="btn-ghost px-3 py-2 text-sm"
        @click="emit('invite')"
      >
        <AppIcon name="users" class="h-4 w-4" />
        <span class="hidden sm:inline">Invite</span>
      </button>

      <button
        v-if="canLeave"
        type="button"
        data-testid="leave-space"
        class="btn-ghost px-3 py-2 text-sm"
        :disabled="leaving"
        title="Leave this space"
        aria-label="Leave space"
        @click="emit('leave')"
      >
        <AppIcon
          :name="leaving ? 'spinner' : 'door-out'"
          class="h-4 w-4"
          :class="leaving ? 'animate-spin' : ''"
        />
        <span class="hidden sm:inline">Leave space</span>
      </button>

      <button
        v-if="isOwner"
        type="button"
        class="btn-ghost px-2.5 py-2 text-sm"
        title="Space settings"
        aria-label="Space settings"
        @click="emit('settings')"
      >
        <AppIcon name="settings" class="h-4 w-4" />
      </button>
    </div>
  </header>
</template>
