<script setup lang="ts">
/**
 * Discover — the global catalogue of PUBLIC spaces the caller is not in yet
 * (refactor v4, plan 05).
 *
 * This page used to be the "knowledge library": it merged `GET /subjects/` with
 * `GET /subjects/public`, grouped the result into private / public / community,
 * filtered client-side and owned the publish/unpublish management UI. All of
 * that moved — the list of spaces I'm in lives on Home, managing my own spaces
 * lives in Settings. What is left is one job: **discovery**.
 *
 *   - ONE endpoint, `subjectsApi.listPublic`, with `exclude_mine: true`, so a
 *     space stops being advertised the moment it's mine (the user's complaint:
 *     "once they add the space to their profile it is redundant to show it").
 *   - Search + sort are SERVER-side (ORCHESTRATOR C4); the filter bar debounces
 *     250ms and every change resets `offset` to 0.
 *   - Pagination is "Load more" and APPENDS, so the list never jumps under the
 *     cursor. `total` / `has_more` come from the response.
 *   - Joining NAVIGATES to the space (v5, report #8) — see `join()` below.
 *
 * Rows are the shared `SpaceRow variant="discover"` (ORCHESTRATOR C5) — the
 * GitHub-repo look lives there, not here.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRouter, type RouteLocationRaw } from 'vue-router'
import { subjectsApi } from '@/api/services'
import { ApiError } from '@/api/client'
import { useToast } from '@/composables/useToast'
import type { DiscoverQuery, DiscoverSort, Subject } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import SpaceRow from '@/components/spaces/SpaceRow.vue'
import SpaceFilterBar from '@/components/spaces/SpaceFilterBar.vue'
import { defaultFilters, toQuery, type SpaceFilterState } from '@/components/spaces/spaceFilters'
import NewSubjectModal from '@/components/home/NewSubjectModal.vue'

/** Page size for the catalogue (also the server default). */
const PAGE_SIZE = 30

const toast = useToast()
const router = useRouter()

const filters = ref<SpaceFilterState>(defaultFilters('discover'))

const spaces = ref<Subject[]>([])
const total = ref(0)
const hasMore = ref(false)
const offset = ref(0)

/** First-page (skeleton) load vs. "Load more" (button spinner) — different UI. */
const loading = ref(true)
const loadingMore = ref(false)
const loadError = ref('')

/**
 * How many public spaces exist when `exclude_mine` is OFF. Only probed when the
 * catalogue comes back empty with no search term, because that is the only
 * moment the answer matters: it separates "you're in every public space" (a
 * compliment) from "nobody has published anything yet" (a call to action).
 * `null` = not probed / probe failed.
 */
const communityTotal = ref<number | null>(null)

/** Ids with a join/leave request in flight — drives `SpaceRow`'s `busy`. */
const busyIds = ref<Set<number>>(new Set())
const isBusy = (id: number) => busyIds.value.has(id)

const showCreate = ref(false)

/**
 * Guards against out-of-order responses: a slow "q=al" landing after a fast
 * "q=alg" would otherwise render the wrong list. Only the newest token writes.
 */
let requestToken = 0

// --- Query ---------------------------------------------------------------- //

const searchTerm = computed(() => filters.value.q.trim())

/**
 * The exact params for one page. Unlike `toQuery`'s minimal form we always send
 * `sort`, `limit`, `offset` and `exclude_mine`: this page's contract with the
 * endpoint is explicit (plan 05 §1) and the values are what the UI shows.
 */
function paramsFor(nextOffset: number): DiscoverQuery {
  const base = toQuery(filters.value, 'discover') as DiscoverQuery
  const params: DiscoverQuery = {
    sort: (base.sort ?? 'newest') as DiscoverSort,
    limit: PAGE_SIZE,
    offset: nextOffset,
    exclude_mine: true,
  }
  if (base.q) params.q = base.q
  return params
}

// --- Loading -------------------------------------------------------------- //

/** (Re)load page 0. Called on mount and on every filter change. */
async function load() {
  const token = ++requestToken
  loading.value = true
  loadError.value = ''
  communityTotal.value = null
  try {
    const res = await subjectsApi.listPublic(paramsFor(0))
    if (token !== requestToken) return
    spaces.value = res.subjects
    total.value = res.total
    hasMore.value = res.has_more
    offset.value = res.subjects.length
    if (res.subjects.length === 0 && !searchTerm.value) await probeCommunity(token)
  } catch (e) {
    if (token !== requestToken) return
    console.error('Failed to load public spaces:', e)
    loadError.value =
      e instanceof ApiError ? e.message : 'Could not load public spaces. Please try again.'
  } finally {
    if (token === requestToken) loading.value = false
  }
}

/**
 * Ask the same endpoint how many public spaces exist in total, ignoring
 * membership. One extra request, only ever fired for an empty unfiltered
 * catalogue — cheap enough to buy an empty state that isn't a lie.
 */
async function probeCommunity(token: number) {
  try {
    const res = await subjectsApi.listPublic({ limit: 1, offset: 0, exclude_mine: false })
    if (token === requestToken) communityTotal.value = res.total
  } catch {
    // Non-fatal: fall back to the neutral "nothing to discover" copy.
  }
}

/** Append the next page; never touches the rows already on screen. */
async function loadMore() {
  if (loadingMore.value || loading.value || !hasMore.value) return
  const token = requestToken
  loadingMore.value = true
  try {
    const res = await subjectsApi.listPublic(paramsFor(offset.value))
    if (token !== requestToken) return
    // Defend against a duplicate row if a space was joined mid-scroll and the
    // server's window shifted underneath us.
    const seen = new Set(spaces.value.map((s) => s.id))
    spaces.value = [...spaces.value, ...res.subjects.filter((s) => !seen.has(s.id))]
    total.value = res.total
    hasMore.value = res.has_more
    offset.value += res.subjects.length
  } catch (e) {
    toast.error(e instanceof ApiError ? e.message : 'Could not load more spaces.')
  } finally {
    if (token === requestToken) loadingMore.value = false
  }
}

onMounted(load)

// Any filter change is a new query: the bar already debounced the typing, so
// refetch immediately and start again from offset 0.
watch(filters, load)

// --- Join / leave --------------------------------------------------------- //

function setBusy(id: number, on: boolean) {
  const next = new Set(busyIds.value)
  if (on) next.add(id)
  else next.delete(id)
  busyIds.value = next
}

/** Drop a row that turned out not to belong in the catalogue (a rejected join). */
function removeRow(id: number): void {
  if (!spaces.value.some((s) => s.id === id)) return
  spaces.value = spaces.value.filter((s) => s.id !== id)
  total.value = Math.max(0, total.value - 1)
  offset.value = Math.max(0, offset.value - 1)
}

/**
 * Where to land after joining `space` (report #8: "when i click join on a space,
 * i should be taken to the space page itself").
 *
 * `owner_username` is nullable — an owner who never picked a handle, or a
 * deleted account — and `/space//slug` is not a route. The old fallback was
 * `/library`, which is a dead end here: Discover queries with `exclude_mine`,
 * so the space you just joined is deliberately hidden. Home is the honest
 * fallback: it lists the spaces you're in, including this one.
 */
function spaceTarget(space: Subject): RouteLocationRaw {
  if (!space.owner_username) return { name: 'home' }
  return {
    name: 'space',
    params: { owner: space.owner_username, subjectSlug: space.slug },
  }
}

/**
 * Join, then GO THERE. This used to remove the row, arm a 10s Undo strip and
 * leave the user staring at the gap where the space had been. The Undo strip is
 * gone with it: it can't survive a navigation, and the Space page now carries a
 * "Leave space" button — a better undo, because it is where the user actually
 * is and it isn't on a ten-second fuse. Matches `JoinPage.joinOrOpen()`.
 */
async function join(space: Subject) {
  if (isBusy(space.id)) return
  setBusy(space.id, true)
  let joined = false
  try {
    await subjectsApi.subscribe(space.id)
    joined = true
  } catch (e) {
    // 400s here mean the row should never have been listed (not public any
    // more, or it's actually mine). Surface the reason and drop it.
    if (e instanceof ApiError && e.status === 400) {
      removeRow(space.id)
      toast.error(e.message)
    } else {
      toast.error(e instanceof ApiError ? e.message : `Couldn't join “${space.name}”.`)
    }
  } finally {
    setBusy(space.id, false)
  }
  // Navigate OUTSIDE the try: an aborted or redirected navigation rejects, and
  // "Couldn't join" would be a lie — the join already succeeded.
  if (!joined) return
  toast.success(`Joined “${space.name}”`)
  await router.push(spaceTarget(space))
}

/**
 * A row can still report `relation: 'member'` when the caller passed
 * `exclude_mine` off, so Discover keeps a leave path of its own.
 */
async function leave(space: Subject) {
  if (isBusy(space.id)) return
  setBusy(space.id, true)
  try {
    await subjectsApi.unsubscribe(space.id)
    // Flip the row back to a joinable one rather than removing it: the user
    // asked to leave, not to make the space disappear mid-click.
    spaces.value = spaces.value.map((s) =>
      s.id === space.id
        ? {
            ...s,
            relation: 'none' as const,
            is_subscribed: false,
            member_count: Math.max(0, s.member_count - 1),
            joined_at: null,
          }
        : s,
    )
    toast.success(`Left “${space.name}”.`)
  } catch (e) {
    toast.error(e instanceof ApiError ? e.message : `Couldn't leave “${space.name}”.`)
  } finally {
    setBusy(space.id, false)
  }
}

// --- Derived UI state ----------------------------------------------------- //

const isEmpty = computed(() => !loading.value && !loadError.value && spaces.value.length === 0)
/** Empty because the search matched nothing. */
const emptyForQuery = computed(() => isEmpty.value && searchTerm.value !== '')
/** Empty because every public space is already mine — the `exclude_mine` state. */
const emptyAllJoined = computed(
  () => isEmpty.value && !searchTerm.value && (communityTotal.value ?? 0) > 0,
)
/** Empty because the community hasn't published anything yet. */
const emptyNoCommunity = computed(() => isEmpty.value && !searchTerm.value && !emptyAllJoined.value)

const countLabel = computed(() => `showing ${spaces.value.length} of ${total.value}`)

function clearSearch() {
  filters.value = { ...filters.value, q: '' }
}

function onCreated(subject: Subject) {
  showCreate.value = false
  toast.success(`Created “${subject.name}”`)
}
</script>

<template>
  <div class="animate-fade-in">
    <!-- ============================== HEADER ============================== -->
    <header class="flex flex-wrap items-end justify-between gap-4">
      <div class="min-w-0">
        <h1 class="font-display text-2xl font-bold tracking-tight text-ink sm:text-3xl">
          Discover spaces
        </h1>
        <p class="mt-1.5 text-sm text-ink-muted">
          Public spaces shared by the PaperMind community. Spaces you already own or joined live on
          <RouterLink to="/" class="text-accent-ink hover:underline">your home page</RouterLink>.
        </p>
      </div>
      <button type="button" class="btn-ghost px-4 py-2 text-sm" @click="showCreate = true">
        <AppIcon name="plus" class="h-4 w-4" />
        New space
      </button>
    </header>

    <!-- ============================== FILTERS ============================= -->
    <div class="mt-6">
      <SpaceFilterBar
        v-model="filters"
        mode="discover"
        :count="loading || loadError ? undefined : total"
        :loading="loading"
      />
    </div>

    <!-- ============================== CONTENT ============================= -->
    <section class="mt-6">
      <!-- Load error -->
      <div v-if="loadError" class="card flex flex-col items-center px-6 py-16 text-center">
        <span
          class="grid h-14 w-14 place-items-center rounded-2xl border border-danger/40 bg-danger/10 text-danger"
        >
          <AppIcon name="alert" class="h-7 w-7" />
        </span>
        <h2 class="mt-5 text-lg font-semibold text-ink">Couldn't load Discover</h2>
        <p class="mt-2 max-w-sm text-sm text-ink-muted">{{ loadError }}</p>
        <button type="button" class="btn-primary mt-6 px-5 py-2.5 text-sm" @click="load">
          <AppIcon name="refresh" class="h-4 w-4" />
          Try again
        </button>
      </div>

      <!-- First page: 5 skeleton rows -->
      <div v-else-if="loading" class="space-y-2.5" aria-busy="true">
        <div v-for="n in 5" :key="n" class="skeleton h-[5.25rem] rounded-xl2" />
      </div>

      <!-- No match for the current search -->
      <div v-else-if="emptyForQuery" class="card flex flex-col items-center px-6 py-14 text-center">
        <span
          class="grid h-12 w-12 place-items-center rounded-2xl border border-line bg-surface-strong text-ink-muted"
        >
          <AppIcon name="search" class="h-6 w-6" />
        </span>
        <h2 class="mt-4 text-base font-semibold text-ink">
          No public spaces match “{{ searchTerm }}”
        </h2>
        <p class="mt-1.5 max-w-sm text-sm text-ink-muted">
          Try a shorter or different search term.
        </p>
        <button type="button" class="btn-ghost mt-5 px-5 py-2.5 text-sm" @click="clearSearch">
          <AppIcon name="close" class="h-4 w-4" />
          Clear search
        </button>
      </div>

      <!-- Everything public is already mine — a good state, not an error -->
      <div
        v-else-if="emptyAllJoined"
        class="card flex flex-col items-center px-6 py-14 text-center"
      >
        <span class="grid h-12 w-12 place-items-center rounded-2xl bg-accent/12 text-accent-ink">
          <AppIcon name="check" class="h-6 w-6" />
        </span>
        <h2 class="mt-4 text-base font-semibold text-ink">You're in every public space</h2>
        <p class="mt-1.5 max-w-sm text-sm text-ink-muted">
          There's nothing left to discover right now. New spaces show up here the moment someone
          publishes one.
        </p>
        <RouterLink to="/" class="btn-primary mt-5 px-5 py-2.5 text-sm">
          <AppIcon name="home" class="h-4 w-4" />
          Go to your spaces
        </RouterLink>
      </div>

      <!-- Nobody has published anything yet -->
      <div
        v-else-if="emptyNoCommunity"
        class="card flex flex-col items-center px-6 py-14 text-center"
      >
        <span class="grid h-12 w-12 place-items-center rounded-2xl bg-accent/12 text-accent-ink">
          <AppIcon name="compass" class="h-6 w-6" />
        </span>
        <h2 class="mt-4 text-base font-semibold text-ink">Nothing to discover yet</h2>
        <p class="mt-1.5 max-w-sm text-sm text-ink-muted">
          No one has published a public space so far. Create one and publish it to get the community
          started.
        </p>
        <button
          type="button"
          class="btn-primary mt-5 px-5 py-2.5 text-sm"
          @click="showCreate = true"
        >
          <AppIcon name="plus" class="h-4 w-4" />
          Create a space
        </button>
      </div>

      <!-- The catalogue -->
      <template v-else>
        <ul class="space-y-2.5" data-test="discover-list">
          <li v-for="space in spaces" :key="space.id">
            <SpaceRow
              :space="space"
              variant="discover"
              :busy="isBusy(space.id)"
              @join="join"
              @leave="leave"
            />
          </li>
        </ul>

        <div class="mt-6 flex flex-col items-center gap-2">
          <button
            v-if="hasMore"
            type="button"
            class="btn-outline px-5 py-2.5 text-sm"
            :disabled="loadingMore"
            @click="loadMore"
          >
            <AppIcon v-if="loadingMore" name="spinner" class="h-4 w-4 animate-spin" />
            <AppIcon v-else name="chevron-down" class="h-4 w-4" />
            {{ loadingMore ? 'Loading…' : 'Load more' }}
          </button>
          <p class="text-xs text-ink-faint" aria-live="polite">{{ countLabel }}</p>
        </div>
      </template>
    </section>

    <NewSubjectModal v-if="showCreate" @close="showCreate = false" @created="onCreated" />
  </div>
</template>
