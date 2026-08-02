<script setup lang="ts">
/**
 * SpaceTabs — the RIGHT pane of the Space workbench: an
 * Overview | Learn | Activity | About strip over the four panes
 * (06-space-workbench §1). `?tab=` is the source of truth; SpacePage owns the
 * query sync and passes the resolved tab down as `modelValue`.
 *
 * Learn stays mounted once visited (v-show) so a quiz attempt or review session
 * survives a tab switch; Overview/Activity/About mount on demand (each fetches
 * or is cheap enough to recreate).
 *
 * This component also PREFETCHES Learn's data (fixes-v5 §05.3). Nothing used to
 * start until the tab was clicked, so the user paid the whole round trip after
 * committing to it. We warm the study store on hover/focus of the Learn tab and
 * once more on idle after the page settles; the store's freshness guard makes
 * repeats free. The `learnMounted` latch below is untouched — we prefetch
 * *data*, not UI, so the expensive component still mounts lazily.
 */
import { computed, ref, watch, onUnmounted } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import { useStudyStore } from '@/stores/study'
import OverviewTab from './OverviewTab.vue'
import LearnTab from './LearnTab.vue'
import ActivityTab from './ActivityTab.vue'
import AboutTab from './AboutTab.vue'
import type { Subject } from '@/types'

/** The four workbench tabs — mirrors SpacePage's `SPACE_TABS`. */
export type SpaceTab = 'overview' | 'learn' | 'activity' | 'about'

const props = defineProps<{
  modelValue: SpaceTab
  subject: Subject
  /** Whether the caller may see the activity feed (owner or explicit member). */
  canViewActivity: boolean
  /** Material open in the workbench — seeds Learn's generate scope. */
  selectedDocumentId?: number | null
  /**
   * Folder open in the workbench — seeds Learn's generate scope when no
   * document is selected. Optional hook for SpacePage: binding it is enough to
   * make "study this folder" one click, no other wiring needed.
   */
  selectedFolderId?: number | null
}>()

const emit = defineEmits<{ (e: 'update:modelValue', tab: SpaceTab): void }>()

const TABS: { id: SpaceTab; label: string; icon: 'compass' | 'graduation' | 'clock' | 'user' }[] = [
  { id: 'overview', label: 'Overview', icon: 'compass' },
  { id: 'learn', label: 'Learn', icon: 'graduation' },
  { id: 'activity', label: 'Activity', icon: 'clock' },
  { id: 'about', label: 'About', icon: 'user' },
]

/** Learn is expensive to rebuild (attempts, review sessions) — keep it alive. */
const learnMounted = ref(props.modelValue === 'learn')
watch(
  () => props.modelValue,
  (tab) => {
    if (tab === 'learn') learnMounted.value = true
  },
)

const docCount = computed(() => props.subject.document_count)

// --- Learn prefetch ---------------------------------------------------------
const study = useStudyStore()

/** Warm the study store. Freshness-guarded + in-flight-deduped by the store. */
function prefetchLearn(): void {
  study.loadAll(props.subject.id).catch(() => {})
}

/** Pointer/keyboard heading for the Learn tab — the cheapest possible signal. */
function onTabIntent(tab: SpaceTab): void {
  if (tab === 'learn') prefetchLearn()
}

/**
 * Idle prefetch, so Learn is usually warm even for a user who never hovers.
 * `requestIdleCallback` is unavailable in Safari and jsdom, hence the timeout.
 */
let idleId: number | null = null
let idleTimer: ReturnType<typeof setTimeout> | null = null

function cancelIdlePrefetch(): void {
  if (idleId !== null && typeof window.cancelIdleCallback === 'function') {
    window.cancelIdleCallback(idleId)
  }
  idleId = null
  if (idleTimer !== null) clearTimeout(idleTimer)
  idleTimer = null
}

function scheduleIdlePrefetch(): void {
  cancelIdlePrefetch()
  if (typeof window.requestIdleCallback === 'function') {
    idleId = window.requestIdleCallback(() => {
      idleId = null
      prefetchLearn()
    })
    return
  }
  idleTimer = setTimeout(() => {
    idleTimer = null
    prefetchLearn()
  }, 1500)
}

watch(
  () => props.subject.id,
  () => {
    // On Learn already? LearnTab's own load covers it — don't double-schedule.
    if (props.modelValue === 'learn') cancelIdlePrefetch()
    else scheduleIdlePrefetch()
  },
  { immediate: true },
)

onUnmounted(cancelIdlePrefetch)
</script>

<template>
  <div class="flex h-full min-h-0 flex-col bg-surface">
    <!-- Tab strip -->
    <div class="flex shrink-0 items-center gap-1 border-b border-line px-2" role="tablist">
      <button
        v-for="t in TABS"
        :key="t.id"
        type="button"
        role="tab"
        :aria-selected="modelValue === t.id"
        class="relative inline-flex items-center gap-1.5 px-3 py-2.5 text-sm font-medium transition-colors after:pointer-events-none after:absolute after:inset-x-2 after:-bottom-px after:h-0.5 after:rounded-full after:bg-accent after:transition-opacity"
        :class="
          modelValue === t.id
            ? 'text-ink after:opacity-100'
            : 'text-ink-muted hover:text-ink after:opacity-0'
        "
        @click="emit('update:modelValue', t.id)"
        @mouseenter="onTabIntent(t.id)"
        @focus="onTabIntent(t.id)"
      >
        <AppIcon :name="t.icon" class="h-4 w-4" />
        {{ t.label }}
        <span
          v-if="t.id === 'overview' && docCount > 0"
          class="rounded-full bg-surface-strong px-1.5 text-xs font-semibold text-ink-soft"
        >
          {{ docCount }}
        </span>
      </button>
    </div>

    <!-- Panels -->
    <div class="min-h-0 flex-1">
      <OverviewTab
        v-if="modelValue === 'overview'"
        :subject="subject"
        :can-view-activity="canViewActivity"
        @go="emit('update:modelValue', $event)"
      />
      <LearnTab
        v-if="learnMounted"
        v-show="modelValue === 'learn'"
        :subject-id="subject.id"
        :selected-document-id="selectedDocumentId ?? null"
        :selected-folder-id="selectedFolderId ?? null"
      />
      <ActivityTab
        v-if="modelValue === 'activity'"
        :subject-id="subject.id"
        :can-view="canViewActivity"
      />
      <AboutTab v-if="modelValue === 'about'" :subject="subject" />
    </div>
  </div>
</template>
