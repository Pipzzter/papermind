<script setup lang="ts">
/**
 * ActivityTab — the space activity feed (PRODUCT §4.8, DECISIONS D5, CONTRACTS
 * C5). Owner/member only: the `GET /subjects/{id}/activity` endpoint 403s for a
 * community browser of a public space, so we GATE the fetch on membership
 * (`canView`) and render a lock hint ("Join this space to see activity") instead.
 * We also treat a 403 from the request itself as the lock state (defensive, in
 * case the membership signal and the backend ever disagree).
 *
 * Each row renders the actor as a linked `UserChip` followed by the human
 * predicate from `formatActivity` (imported from `@/utils/activity` — NOT
 * reimplemented) and a relative time, newest first.
 */
import { ref, watch } from 'vue'
import { subjectsApi } from '@/api/services'
import { ApiError } from '@/api/client'
import { formatActivity } from '@/utils/activity'
import AppIcon from '@/components/ui/AppIcon.vue'
import UserChip from '@/components/ui/UserChip.vue'
import { relativeTime } from './time'
import type { ActivityEventInfo } from '@/types'

const props = defineProps<{
  subjectId: number
  /** Whether the caller may see the feed (owner or explicit member). */
  canView: boolean
}>()

const events = ref<ActivityEventInfo[]>([])
const loading = ref(false)
const error = ref('')
/** Set when the endpoint 403s despite `canView` — falls back to the lock hint. */
const locked = ref(false)

let requestId = 0

async function load() {
  if (!props.canView) return
  const rid = ++requestId
  loading.value = true
  error.value = ''
  locked.value = false
  try {
    const list = await subjectsApi.activity(props.subjectId)
    if (rid !== requestId) return
    events.value = list
  } catch (e) {
    if (rid !== requestId) return
    if (e instanceof ApiError && e.status === 403) {
      locked.value = true
    } else {
      error.value = e instanceof Error ? e.message : 'Failed to load activity.'
    }
  } finally {
    if (rid === requestId) loading.value = false
  }
}

watch(
  () => [props.subjectId, props.canView] as const,
  () => {
    events.value = []
    if (props.canView) load()
  },
  { immediate: true },
)
</script>

<template>
  <div class="scroll-thin h-full overflow-y-auto px-3 py-3">
    <!-- Community non-member (or a defensive 403): the lock hint -->
    <div
      v-if="!canView || locked"
      class="flex h-full flex-col items-center justify-center px-6 py-10 text-center"
    >
      <span class="grid h-12 w-12 place-items-center rounded-xl2 bg-surface-strong text-ink-soft">
        <AppIcon name="lock" class="h-6 w-6" />
      </span>
      <p class="mt-3 font-display text-lg font-medium text-ink">Members only</p>
      <p class="mt-1 max-w-xs text-sm text-ink-muted">
        Join this space to see who added what and follow its recent activity.
      </p>
    </div>

    <!-- Loading skeletons -->
    <ul v-else-if="loading" class="space-y-1">
      <li v-for="n in 5" :key="n" class="flex items-center gap-3 py-2">
        <div class="skeleton h-5 w-5 rounded-full" />
        <div class="skeleton h-4 flex-1 rounded" />
      </li>
    </ul>

    <!-- Error -->
    <div
      v-else-if="error"
      class="mx-auto mt-4 flex max-w-sm flex-col items-center rounded-xl border border-danger/40 bg-danger/10 px-5 py-6 text-center"
    >
      <AppIcon name="alert" class="h-5 w-5 text-danger" />
      <p class="mt-2 text-sm text-danger">{{ error }}</p>
      <button type="button" class="btn-ghost mt-3 px-4 py-2 text-sm" @click="load">Retry</button>
    </div>

    <!-- Empty -->
    <div
      v-else-if="events.length === 0"
      class="flex h-full flex-col items-center justify-center px-6 py-10 text-center"
    >
      <span class="grid h-12 w-12 place-items-center rounded-xl2 bg-accent/12 text-accent-ink">
        <AppIcon name="clock" class="h-6 w-6" />
      </span>
      <p class="mt-3 font-display text-lg font-medium text-ink">No activity yet</p>
      <p class="mt-1 max-w-xs text-sm text-ink-muted">
        Uploads, joins and changes to this space will show up here.
      </p>
    </div>

    <!-- Feed (newest first — the API already orders it) -->
    <ul v-else class="divide-y divide-line-soft">
      <li v-for="event in events" :key="event.id" class="flex items-start gap-2 py-2.5">
        <div class="flex min-w-0 flex-1 flex-wrap items-center gap-x-1.5 gap-y-0.5 text-sm text-ink-soft">
          <UserChip :user="event.actor" size="sm" />
          <span class="min-w-0">{{ formatActivity(event) }}</span>
        </div>
        <time
          class="shrink-0 pt-0.5 text-xs text-ink-faint"
          :datetime="event.created_at"
          :title="event.created_at"
        >
          {{ relativeTime(event.created_at) }}
        </time>
      </li>
    </ul>
  </div>
</template>
