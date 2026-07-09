<script setup lang="ts">
/**
 * Search + filter + sort toolbar for the Knowledge Library (Session 2).
 *
 * Purely presentational: it two-way binds each facet via `defineModel` and lets
 * the page run the actual client-side filtering/sorting (see librarySpaces.ts).
 * Facets: a search box (name/description), a visibility segmented control
 * (All / Private / Public), a membership segmented control (All / Owned /
 * Added), a "Has documents" toggle, and a sort <select>.
 */
import { computed } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import {
  DEFAULT_FILTERS,
  hasActiveFilters,
  type VisibilityFilter,
  type MembershipFilter,
  type SortKey,
} from './librarySpaces'

const search = defineModel<string>('search', { required: true })
const visibility = defineModel<VisibilityFilter>('visibility', { required: true })
const membership = defineModel<MembershipFilter>('membership', { required: true })
const hasDocuments = defineModel<boolean>('hasDocuments', { required: true })
const sort = defineModel<SortKey>('sort', { required: true })

defineProps<{
  /** Total spaces before filtering. */
  total: number
  /** Spaces currently shown (after filtering). */
  shown: number
}>()

const visibilityOptions: { value: VisibilityFilter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'private', label: 'Private' },
  { value: 'public', label: 'Public' },
]
const membershipOptions: { value: MembershipFilter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'owned', label: 'Owned' },
  { value: 'added', label: 'Added' },
]
const sortOptions: { value: SortKey; label: string }[] = [
  { value: 'name', label: 'Name (A–Z)' },
  { value: 'documents', label: 'Most documents' },
  { value: 'members', label: 'Most members' },
  { value: 'newest', label: 'Newest' },
]

const filtersActive = computed(() =>
  hasActiveFilters({
    search: search.value,
    visibility: visibility.value,
    membership: membership.value,
    hasDocuments: hasDocuments.value,
    sort: sort.value,
  }),
)

function clearFilters() {
  search.value = DEFAULT_FILTERS.search
  visibility.value = DEFAULT_FILTERS.visibility
  membership.value = DEFAULT_FILTERS.membership
  hasDocuments.value = DEFAULT_FILTERS.hasDocuments
  // Sort is intentionally left as-is — it isn't a "filter".
}
</script>

<template>
  <section class="card p-4 sm:p-5" aria-label="Search and filter spaces">
    <!-- Row 1: search + sort -->
    <div class="flex flex-col gap-3 sm:flex-row sm:items-center">
      <div class="relative flex-1">
        <AppIcon
          name="search"
          class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted"
        />
        <input
          v-model="search"
          type="search"
          aria-label="Search spaces by name or description"
          placeholder="Search spaces…"
          class="w-full rounded-xl2 border border-line bg-surface-soft py-2.5 pl-9 pr-9 text-sm text-ink shadow-soft transition-colors placeholder:text-ink-faint hover:border-line-strong focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/25"
        />
        <button
          v-if="search"
          type="button"
          class="absolute right-2.5 top-1/2 grid h-6 w-6 -translate-y-1/2 place-items-center rounded-md text-ink-muted transition-colors hover:bg-surface-strong hover:text-ink"
          aria-label="Clear search"
          @click="search = ''"
        >
          <AppIcon name="close" class="h-3.5 w-3.5" />
        </button>
      </div>

      <label class="flex items-center gap-2 text-sm text-ink-muted">
        <span class="shrink-0">Sort</span>
        <select
          v-model="sort"
          aria-label="Sort spaces"
          class="rounded-xl2 border border-line bg-surface-soft py-2.5 pl-3 pr-8 text-sm text-ink shadow-soft transition-colors hover:border-line-strong focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/25"
        >
          <option v-for="opt in sortOptions" :key="opt.value" :value="opt.value">
            {{ opt.label }}
          </option>
        </select>
      </label>
    </div>

    <!-- Row 2: segmented filters + has-docs + clear -->
    <div class="mt-3 flex flex-wrap items-center gap-x-5 gap-y-3">
      <!-- Visibility -->
      <div class="flex items-center gap-2">
        <span class="text-xs font-medium uppercase tracking-wide text-ink-faint">Visibility</span>
        <div
          class="inline-flex rounded-xl2 border border-line bg-surface-soft p-1"
          role="group"
          aria-label="Filter by visibility"
        >
          <button
            v-for="opt in visibilityOptions"
            :key="opt.value"
            type="button"
            class="rounded-lg px-3 py-1.5 text-sm font-medium transition-colors"
            :class="
              visibility === opt.value
                ? 'bg-surface-strong text-ink shadow-soft'
                : 'text-ink-muted hover:text-ink'
            "
            :aria-pressed="visibility === opt.value"
            @click="visibility = opt.value"
          >
            {{ opt.label }}
          </button>
        </div>
      </div>

      <!-- Membership -->
      <div class="flex items-center gap-2">
        <span class="text-xs font-medium uppercase tracking-wide text-ink-faint">Membership</span>
        <div
          class="inline-flex rounded-xl2 border border-line bg-surface-soft p-1"
          role="group"
          aria-label="Filter by membership"
        >
          <button
            v-for="opt in membershipOptions"
            :key="opt.value"
            type="button"
            class="rounded-lg px-3 py-1.5 text-sm font-medium transition-colors"
            :class="
              membership === opt.value
                ? 'bg-surface-strong text-ink shadow-soft'
                : 'text-ink-muted hover:text-ink'
            "
            :aria-pressed="membership === opt.value"
            @click="membership = opt.value"
          >
            {{ opt.label }}
          </button>
        </div>
      </div>

      <!-- Has documents -->
      <button
        type="button"
        class="inline-flex items-center gap-2 rounded-xl2 border px-3 py-1.5 text-sm font-medium transition-colors"
        :class="
          hasDocuments
            ? 'border-accent/40 bg-accent/10 text-accent-ink'
            : 'border-line bg-surface-soft text-ink-muted hover:text-ink'
        "
        :aria-pressed="hasDocuments"
        @click="hasDocuments = !hasDocuments"
      >
        <AppIcon name="document" class="h-4 w-4" />
        Has documents
      </button>

      <!-- Clear + result count -->
      <div class="ml-auto flex items-center gap-3">
        <span class="text-xs text-ink-muted" aria-live="polite">
          Showing {{ shown }} of {{ total }}
        </span>
        <button
          v-if="filtersActive"
          type="button"
          class="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm font-medium text-ink-muted transition-colors hover:bg-surface-soft hover:text-ink"
          @click="clearFilters"
        >
          <AppIcon name="close" class="h-3.5 w-3.5" />
          Clear
        </button>
      </div>
    </div>
  </section>
</template>
