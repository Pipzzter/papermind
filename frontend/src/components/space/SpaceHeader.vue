<script setup lang="ts">
/**
 * SpaceHeader — the Space page's header row (PRODUCT §4.8, DESIGN §5–§7):
 * Playfair space name, owner `UserChip`, a Private/Public visibility badge, the
 * member avatar stack, and the role-aware action cluster.
 *
 * Roles are derived from the resolved per-caller Subject (CONTRACTS C3, verified
 * against the backend): `is_owner`; a "member" is the owner OR an explicit member
 * (`is_subscribed` — the resolver sets this true for any non-owner with a
 * subject_members row); a "community viewer" is a non-member on a public space,
 * who may Subscribe. Navigation actions (Open chat / Study) are RouterLinks;
 * modal/side-effect actions are emitted to the parent SpacePage.
 */
import { computed } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import UserChip from '@/components/ui/UserChip.vue'
import MemberAvatarStack from './MemberAvatarStack.vue'
import type { Subject, MemberSummary } from '@/types'

const props = defineProps<{
  subject: Subject
  /** Owner handle to build owner-scoped chat/study URLs (route owner as fallback). */
  ownerHandle: string | null
  members: MemberSummary | null
  membersLoading?: boolean
  /** True while a subscribe/unsubscribe request is in flight. */
  subscribing?: boolean
}>()

const emit = defineEmits<{
  (e: 'upload'): void
  (e: 'invite'): void
  (e: 'settings'): void
  (e: 'subscribe'): void
}>()

const isOwner = computed(() => props.subject.is_owner)
/** Owner or an explicit member (can upload + see activity). */
const isMember = computed(() => props.subject.is_owner || !!props.subject.is_subscribed)
/** A non-member viewing a public space — may add it to their library. */
const isCommunityViewer = computed(() => props.subject.is_global && !isMember.value)

const chatTo = computed(() =>
  props.ownerHandle
    ? { name: 'chat-subject', params: { owner: props.ownerHandle, subjectSlug: props.subject.slug } }
    : { name: 'chat' },
)
const studyTo = computed(() =>
  props.ownerHandle
    ? { name: 'study', params: { owner: props.ownerHandle, subjectSlug: props.subject.slug } }
    : { name: 'study' },
)

const memberCount = computed(() => props.members?.count ?? props.subject.member_count)
</script>

<template>
  <div class="flex flex-col gap-4 border-b border-line pb-5 lg:flex-row lg:items-start lg:justify-between">
    <!-- Identity -->
    <div class="min-w-0">
      <div class="flex flex-wrap items-center gap-2">
        <!-- Visibility badge (DESIGN §6) -->
        <span
          v-if="subject.is_global"
          class="inline-flex items-center gap-1 rounded-full border border-success/30 bg-success/10 px-2.5 py-1 text-xs font-medium text-success"
        >
          <AppIcon name="globe" class="h-3 w-3" />
          Public
        </span>
        <span
          v-else
          class="inline-flex items-center gap-1 rounded-full border border-line bg-surface-strong px-2.5 py-1 text-xs font-medium text-ink-soft"
        >
          <AppIcon name="lock" class="h-3 w-3" />
          Private
        </span>
      </div>

      <h1 class="mt-2 truncate font-display text-3xl font-bold text-ink">{{ subject.name }}</h1>

      <div class="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
        <UserChip :user="subject.owner ?? null" size="sm" subtitle="Owner" />

        <div class="flex items-center gap-2">
          <MemberAvatarStack
            v-if="members && members.members.length"
            :members="members.members"
            :count="members.count"
          />
          <span class="text-sm text-ink-muted">
            {{ memberCount }} member{{ memberCount === 1 ? '' : 's' }}
          </span>
        </div>
      </div>
    </div>

    <!-- Actions -->
    <div class="flex flex-wrap items-center gap-2">
      <button
        v-if="isCommunityViewer"
        type="button"
        class="btn-outline px-3.5 py-2.5 text-sm"
        :disabled="subscribing"
        @click="emit('subscribe')"
      >
        <AppIcon :name="subscribing ? 'spinner' : 'plus'" class="h-4 w-4" :class="subscribing ? 'animate-spin' : ''" />
        Add to library
      </button>

      <RouterLink :to="chatTo" class="btn-primary px-3.5 py-2.5 text-sm">
        <AppIcon name="chat" class="h-4 w-4" />
        Open chat
      </RouterLink>

      <RouterLink :to="studyTo" class="btn-ghost px-3.5 py-2.5 text-sm">
        <AppIcon name="graduation" class="h-4 w-4" />
        Study
      </RouterLink>

      <button
        v-if="isMember"
        type="button"
        class="btn-ghost px-3.5 py-2.5 text-sm"
        @click="emit('upload')"
      >
        <AppIcon name="upload" class="h-4 w-4" />
        Upload
      </button>

      <button
        v-if="isOwner"
        type="button"
        class="btn-ghost px-3.5 py-2.5 text-sm"
        @click="emit('invite')"
      >
        <AppIcon name="users" class="h-4 w-4" />
        Invite
      </button>

      <button
        v-if="isOwner"
        type="button"
        class="btn-ghost px-3 py-2.5 text-sm"
        title="Space settings"
        aria-label="Space settings"
        @click="emit('settings')"
      >
        <AppIcon name="settings" class="h-4 w-4" />
      </button>
    </div>
  </div>
</template>
