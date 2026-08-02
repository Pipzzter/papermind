<script setup lang="ts">
/**
 * SpaceFilterBar — the shared search / facet / sort strip above a space list
 * (plan 03 §6). One component for Home ('mine') and Discover ('discover'); the
 * only difference is the sort vocabulary and whether the visibility/relation
 * segments render at all.
 *
 * Every emit is a request to REFETCH (filtering is server-side now — see
 * ORCHESTRATOR C4), so the search box debounces 250ms locally and the facets,
 * which are single deliberate clicks, emit immediately. The component is fully
 * controlled: it never mutates `modelValue`, it emits a fresh object.
 *
 * Pure state helpers live in ./spaceFilters.ts so they can be tested without
 * mounting anything.
 */
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import {
  DISCOVER_SORTS,
  MY_SPACE_SORTS,
  defaultFilters,
  hasActiveFilters,
  type SpaceFilterMode,
  type SpaceFilterState,
} from './spaceFilters'

const props = withDefaults(
  defineProps<{
    modelValue: SpaceFilterState
    mode: SpaceFilterMode
    /** Result count shown next to the controls; omit to hide it. */
    count?: number
    /** True while the parent is refetching — shows a spinner in the search box. */
    loading?: boolean
  }>(),
  { count: undefined, loading: false },
)

const emit = defineEmits<{ 'update:modelValue': [SpaceFilterState] }>()

const isMine = computed(() => props.mode === 'mine')
const sortOptions = computed<{ value: string; label: string }[]>(() =>
  isMine.value ? MY_SPACE_SORTS : DISCOVER_SORTS,
)
const showClear = computed(() => hasActiveFilters(props.modelValue, props.mode))

/** Emit a copy with `patch` applied — never mutate the incoming object. */
function patch(part: Partial<SpaceFilterState>) {
  emit('update:modelValue', { ...props.modelValue, ...part })
}

// --- Search: local mirror + 250ms debounce -------------------------------
const localQ = ref(props.modelValue.q)
let timer: ReturnType<typeof setTimeout> | null = null

function cancelPending() {
  if (timer !== null) {
    clearTimeout(timer)
    timer = null
  }
}

// Keep the input in sync when the parent resets/replaces the state (e.g.
// "Clear", or a filter restored from the URL) without re-firing the debounce.
watch(
  () => props.modelValue.q,
  (q) => {
    if (q !== localQ.value) {
      cancelPending()
      localQ.value = q
    }
  },
)

function onSearchInput() {
  cancelPending()
  const value = localQ.value
  timer = setTimeout(() => {
    timer = null
    patch({ q: value })
  }, 250)
}

/** Enter should not wait out the debounce. */
function flushSearch() {
  cancelPending()
  if (localQ.value !== props.modelValue.q) patch({ q: localQ.value })
}

function clearSearch() {
  cancelPending()
  localQ.value = ''
  patch({ q: '' })
}

function clearAll() {
  cancelPending()
  const next = defaultFilters(props.mode)
  localQ.value = next.q
  emit('update:modelValue', next)
}

onBeforeUnmount(cancelPending)

// --- Segmented controls ---------------------------------------------------
const VISIBILITY_OPTIONS: { value: SpaceFilterState['visibility']; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'public', label: 'Public' },
  { value: 'private', label: 'Private' },
]
const RELATION_OPTIONS: { value: SpaceFilterState['relation']; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'owner', label: 'Owned' },
  { value: 'member', label: 'Joined' },
]

const SEG_BASE =
  'rounded-lg px-2.5 py-1 text-xs font-medium transition-colors focus-visible:outline-none'
function segClass(active: boolean): string {
  return active
    ? `${SEG_BASE} bg-surface text-ink shadow-soft`
    : `${SEG_BASE} text-ink-muted hover:text-ink`
}

const countLabel = computed(() =>
  props.count === undefined ? '' : `${props.count} space${props.count === 1 ? '' : 's'}`,
)
</script>

<template>
  <div class="flex flex-wrap items-center gap-2">
    <!-- Search -->
    <div class="relative min-w-[12rem] flex-1 basis-64">
      <AppIcon
        name="search"
        class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-faint"
      />
      <input
        v-model="localQ"
        type="search"
        :placeholder="isMine ? 'Search your spaces' : 'Search public spaces'"
        aria-label="Search spaces"
        class="w-full rounded-xl2 border border-line bg-surface py-2 pl-9 pr-9 text-sm text-ink transition-colors placeholder:text-ink-faint hover:border-line-strong focus:border-accent focus:outline-none"
        @input="onSearchInput"
        @keydown.enter.prevent="flushSearch"
      />
      <AppIcon
        v-if="loading"
        name="spinner"
        class="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 animate-spin text-accent"
      />
      <button
        v-else-if="localQ"
        type="button"
        aria-label="Clear search"
        class="absolute right-2 top-1/2 grid h-6 w-6 -translate-y-1/2 place-items-center rounded-md text-ink-faint transition-colors hover:text-ink"
        @click="clearSearch"
      >
        <AppIcon name="close" class="h-3.5 w-3.5" />
      </button>
    </div>

    <!-- Visibility (own spaces only — Discover is public by definition) -->
    <div
      v-if="isMine"
      class="flex items-center gap-0.5 rounded-xl2 border border-line bg-surface-soft p-0.5"
      role="group"
      aria-label="Filter by visibility"
    >
      <button
        v-for="opt in VISIBILITY_OPTIONS"
        :key="opt.value"
        type="button"
        :class="segClass(modelValue.visibility === opt.value)"
        :aria-pressed="modelValue.visibility === opt.value"
        @click="patch({ visibility: opt.value })"
      >
        {{ opt.label }}
      </button>
    </div>

    <!-- Relation (own spaces only — Discover excludes spaces you are in) -->
    <div
      v-if="isMine"
      class="flex items-center gap-0.5 rounded-xl2 border border-line bg-surface-soft p-0.5"
      role="group"
      aria-label="Filter by role"
    >
      <button
        v-for="opt in RELATION_OPTIONS"
        :key="opt.value"
        type="button"
        :class="segClass(modelValue.relation === opt.value)"
        :aria-pressed="modelValue.relation === opt.value"
        @click="patch({ relation: opt.value })"
      >
        {{ opt.label }}
      </button>
    </div>

    <!-- Sort -->
    <label class="flex items-center gap-1.5 text-xs text-ink-muted">
      <span class="sr-only sm:not-sr-only">Sort</span>
      <select
        :value="modelValue.sort"
        aria-label="Sort spaces"
        class="rounded-xl2 border border-line bg-surface px-2.5 py-2 text-sm text-ink transition-colors hover:border-line-strong focus:border-accent focus:outline-none"
        @change="patch({ sort: ($event.target as HTMLSelectElement).value })"
      >
        <option v-for="opt in sortOptions" :key="opt.value" :value="opt.value">
          {{ opt.label }}
        </option>
      </select>
    </label>

    <button v-if="showClear" type="button" class="btn-ghost px-3 py-2 text-sm" @click="clearAll">
      Clear
    </button>

    <span v-if="countLabel" class="ml-auto text-xs text-ink-muted" aria-live="polite">
      {{ countLabel }}
    </span>
  </div>
</template>
