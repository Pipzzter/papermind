<script setup lang="ts">
/**
 * OverviewTab — the workbench's default right-pane tab (06-space-workbench §5).
 *
 * A cheap "what is this space" summary: the description, a stat strip
 * (materials / members, plus guides / quizzes / decks ONLY when the study store
 * already loaded them — Overview never triggers a study fetch of its own), the
 * member list off `subject.members` (free, ORCHESTRATOR C3), and the last few
 * activity entries with a "See all" that switches to the Activity tab.
 *
 * Activity is membership-gated exactly like `ActivityTab`: the endpoint 403s for
 * a community browser, so non-members get a muted explanation instead of a
 * failed request.
 */
import { computed, ref, watch } from 'vue'
import { subjectsApi } from '@/api/services'
import { useStudyStore } from '@/stores/study'
import { formatActivity } from '@/utils/activity'
import AppIcon from '@/components/ui/AppIcon.vue'
import UserChip from '@/components/ui/UserChip.vue'
import { formatDate, relativeTime } from './time'
import type { ActivityEventInfo, Subject } from '@/types'

const props = defineProps<{
  subject: Subject
  /** Whether the caller may see the activity feed (owner or explicit member). */
  canViewActivity: boolean
}>()

const emit = defineEmits<{ (e: 'go', tab: 'learn' | 'activity' | 'about'): void }>()

const study = useStudyStore()

/** Only render study counts when Learn already populated the store. */
const studyEntry = computed(() => study.studyFor(props.subject.id))
const studyLoaded = computed(() => studyEntry.value.loaded)

interface Stat {
  key: string
  label: string
  value: number
  icon: 'document' | 'users' | 'book-open' | 'quiz' | 'cards'
}

const stats = computed<Stat[]>(() => {
  const base: Stat[] = [
    { key: 'materials', label: 'Materials', value: props.subject.document_count, icon: 'document' },
    { key: 'members', label: 'Members', value: props.subject.member_count, icon: 'users' },
  ]
  if (!studyLoaded.value) return base
  return [
    ...base,
    { key: 'guides', label: 'Guides', value: studyEntry.value.guides.length, icon: 'book-open' },
    { key: 'quizzes', label: 'Quizzes', value: studyEntry.value.quizzes.length, icon: 'quiz' },
    { key: 'decks', label: 'Decks', value: studyEntry.value.decks.length, icon: 'cards' },
  ]
})

const created = computed(() => formatDate(props.subject.created_at))
const updated = computed(() => relativeTime(props.subject.last_activity_at))

// --- Recent activity (max 5) ------------------------------------------------
const events = ref<ActivityEventInfo[]>([])
const loadingEvents = ref(false)
let requestId = 0

async function loadActivity() {
  if (!props.canViewActivity) return
  const rid = ++requestId
  loadingEvents.value = true
  try {
    const list = await subjectsApi.activity(props.subject.id, 5)
    if (rid === requestId) events.value = list.slice(0, 5)
  } catch {
    // Non-blocking: Overview simply omits the feed if it can't be loaded.
    if (rid === requestId) events.value = []
  } finally {
    if (rid === requestId) loadingEvents.value = false
  }
}

watch(
  () => [props.subject.id, props.canViewActivity] as const,
  () => {
    events.value = []
    loadActivity()
  },
  { immediate: true },
)
</script>

<template>
  <div class="scroll-thin h-full overflow-y-auto px-4 py-4 sm:px-6">
    <div class="mx-auto max-w-3xl space-y-6">
      <!-- Description -->
      <section>
        <p v-if="subject.description" class="text-sm leading-relaxed text-ink-soft">
          {{ subject.description }}
        </p>
        <p v-else class="text-sm italic text-ink-faint">No description yet.</p>
        <p class="mt-2 text-xs text-ink-faint">
          <template v-if="created">Created {{ created }}</template>
          <template v-if="created && updated"> · </template>
          <template v-if="updated">Updated {{ updated }}</template>
        </p>
      </section>

      <!-- Stat tiles -->
      <section class="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-5">
        <div
          v-for="s in stats"
          :key="s.key"
          class="rounded-xl2 border border-line bg-surface-soft/60 px-3 py-2.5"
        >
          <p class="flex items-center gap-1.5 text-xs font-medium text-ink-muted">
            <AppIcon :name="s.icon" class="h-3.5 w-3.5" />
            {{ s.label }}
          </p>
          <p class="mt-1 font-display text-xl font-semibold text-ink">{{ s.value }}</p>
        </div>
      </section>

      <!-- Members -->
      <section>
        <div class="mb-2 flex items-center justify-between">
          <h2 class="text-xs font-semibold uppercase tracking-wide text-ink-muted">Members</h2>
          <span class="text-xs text-ink-faint">
            {{ subject.member_count }} total
          </span>
        </div>
        <ul v-if="subject.members.length" class="flex flex-wrap gap-x-4 gap-y-2">
          <li v-for="m in subject.members" :key="m.id">
            <UserChip :user="m" size="sm" />
          </li>
        </ul>
        <p v-else class="text-sm text-ink-muted">No members listed yet.</p>
      </section>

      <!-- Recent activity -->
      <section>
        <div class="mb-2 flex items-center justify-between">
          <h2 class="text-xs font-semibold uppercase tracking-wide text-ink-muted">
            Recent activity
          </h2>
          <button
            v-if="canViewActivity"
            type="button"
            class="text-xs font-medium text-accent-ink transition-colors hover:text-accent"
            @click="emit('go', 'activity')"
          >
            See all
          </button>
        </div>

        <p v-if="!canViewActivity" class="text-sm text-ink-muted">
          Join this space to follow who added what.
        </p>

        <ul v-else-if="loadingEvents" class="space-y-1" aria-hidden="true">
          <li v-for="n in 3" :key="n" class="flex items-center gap-3 py-2">
            <div class="skeleton h-5 w-5 rounded-full" />
            <div class="skeleton h-4 flex-1 rounded" />
          </li>
        </ul>

        <p v-else-if="events.length === 0" class="text-sm text-ink-muted">
          Uploads, joins and changes to this space will show up here.
        </p>

        <ul v-else class="divide-y divide-line-soft">
          <li v-for="event in events" :key="event.id" class="flex items-start gap-2 py-2">
            <div
              class="flex min-w-0 flex-1 flex-wrap items-center gap-x-1.5 gap-y-0.5 text-sm text-ink-soft"
            >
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
      </section>

      <!-- Jump to Learn -->
      <section class="rounded-xl2 border border-accent/25 bg-accent/10 p-4">
        <p class="flex items-center gap-2 font-display text-base font-semibold text-ink">
          <AppIcon name="graduation" class="h-4 w-4 text-accent-ink" />
          Learn from this space
        </p>
        <p class="mt-1 text-sm text-ink-muted">
          Generate study guides, quizzes and flashcard decks from these materials.
        </p>
        <button type="button" class="btn-primary mt-3 px-4 py-2 text-sm" @click="emit('go', 'learn')">
          <AppIcon name="sparkles" class="h-4 w-4" />
          Open Learn
        </button>
      </section>
    </div>
  </div>
</template>
