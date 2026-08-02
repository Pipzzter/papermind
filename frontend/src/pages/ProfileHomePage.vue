<script setup lang="ts">
/**
 * ProfileHomePage — the authenticated `/` (refactor v4, plan 04).
 *
 * Replaces the old DashboardView ("quick action cards + 6 space cards"), which
 * was a dashboard rather than a profile. Three stacked sections:
 *
 *   1. Identity      — avatar, local-time greeting, name/handle/bio + the
 *                      Profile settings / public profile / New space actions.
 *   2. My spaces     — every space I own or joined, as ROWS, newest-active
 *                      first, with server-side search / facets / sort.
 *   3. Recent chats  — the one genuinely useful bit of the old dashboard,
 *                      demoted to a compact list and hidden when empty.
 *
 * Filtering is SERVER-side (ORCHESTRATOR C4): every filter-bar emit refetches
 * `GET /subjects/` with the translated params. The bar debounces typing, so the
 * network cost is one request per settled query, and a monotonic request id
 * drops out-of-order responses.
 *
 * The layout supplies the `max-w-7xl` page padding (`meta.shell: 'page'`), so
 * this page never sets its own outer width.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { subjectsApi } from '@/api/services'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'
import { useToast } from '@/composables/useToast'
import type { ConversationSummary, MySpacesQuery, Subject } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'
import ProfileIdentityCard from '@/components/profile/ProfileIdentityCard.vue'
import SpaceRow from '@/components/spaces/SpaceRow.vue'
import SpaceFilterBar from '@/components/spaces/SpaceFilterBar.vue'
import NewSubjectModal from '@/components/home/NewSubjectModal.vue'
import {
  defaultFilters,
  hasActiveFilters,
  toQuery,
  type SpaceFilterState,
} from '@/components/spaces/spaceFilters'
import { relativeTime } from '@/components/space/time'

const auth = useAuthStore()
const chat = useChatStore()
const toast = useToast()

// --- My spaces ------------------------------------------------------------
const filters = ref<SpaceFilterState>(defaultFilters('mine'))
const spaces = ref<Subject[]>([])
const loading = ref(true)
const error = ref('')
/** True once a fetch has completed, so we don't flash an empty state first. */
const loadedOnce = ref(false)
const showNewSpace = ref(false)

/**
 * subject_id -> Subject, to build a conversation's owner-scoped chat URL.
 * Accumulated across fetches (never pruned) so a narrowing filter can't break
 * the links in the "Recent conversations" section.
 */
const spacesById = ref(new Map<number, Subject>())

/**
 * Guards against out-of-order responses: a slow "a" must not overwrite a fast
 * "ab". Only the newest in-flight request is allowed to write the list.
 */
let requestId = 0

const filtersActive = computed(() => hasActiveFilters(filters.value, 'mine'))

/**
 * `toQuery` is typed as the union of both endpoints' params because one filter
 * bar drives two lists; in 'mine' mode it only ever produces the MySpacesQuery
 * half.
 */
async function loadSpaces() {
  const id = ++requestId
  loading.value = true
  error.value = ''
  try {
    const res = await subjectsApi.list(toQuery(filters.value, 'mine') as MySpacesQuery)
    if (id !== requestId) return
    spaces.value = res.subjects
    for (const s of res.subjects) spacesById.value.set(s.id, s)
    loadedOnce.value = true
  } catch (e) {
    if (id !== requestId) return
    error.value = e instanceof Error ? e.message : 'Could not load your spaces.'
  } finally {
    if (id === requestId) loading.value = false
  }
}

function onFiltersUpdate(next: SpaceFilterState) {
  filters.value = next
}

function clearFilters() {
  filters.value = defaultFilters('mine')
}

// Any filter change is a refetch — the bar already debounced the typing.
watch(filters, loadSpaces)

async function onSpaceCreated() {
  showNewSpace.value = false
  toast.success('Space created')
  await loadSpaces()
}

// --- Recent conversations (lifted from the retired DashboardView) ----------
/** Top 5; the store list is already newest-activity-first. */
const recentConversations = computed(() => chat.conversations.slice(0, 5))

function conversationLink(conv: ConversationSummary): string {
  const space = spacesById.value.get(conv.subject_id)
  if (space?.owner_username) return `/chat/${space.owner_username}/${space.slug}?c=${conv.id}`
  return '/chat'
}

// --- Row actions ----------------------------------------------------------
function spaceRoute(space: Subject, tab?: 'learn'): string | null {
  if (!space.owner_username) return null
  const base = `/space/${space.owner_username}/${space.slug}`
  return tab ? `${base}?tab=${tab}` : base
}

function chatRoute(space: Subject): string | null {
  return space.owner_username ? `/chat/${space.owner_username}/${space.slug}` : null
}

// --- Boot -----------------------------------------------------------------
onMounted(async () => {
  // Conversations are decorative here: a failure must not blank the page or
  // steal the spaces error slot, so it only warns.
  const [, convs] = await Promise.allSettled([loadSpaces(), chat.loadAllConversations()])
  if (convs.status === 'rejected') {
    console.error('Failed to load recent conversations:', convs.reason)
  }
})
</script>

<template>
  <div class="animate-fade-in space-y-10">
    <!-- ======================== 1. Identity ======================== -->
    <ProfileIdentityCard :user="auth.user" @new-space="showNewSpace = true" />

    <!-- ======================== 2. My spaces ======================= -->
    <section aria-labelledby="my-spaces-heading">
      <div class="flex flex-wrap items-baseline justify-between gap-3">
        <h2 id="my-spaces-heading" class="font-display text-lg font-semibold text-ink">
          My spaces
          <span v-if="loadedOnce" class="ml-1 text-sm font-normal text-ink-muted">
            ({{ spaces.length }})
          </span>
        </h2>
        <RouterLink
          to="/library"
          class="inline-flex items-center gap-1 rounded text-sm font-medium text-accent-ink transition-colors hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
        >
          Discover spaces
          <AppIcon name="arrow-right" class="h-4 w-4" />
        </RouterLink>
      </div>

      <div class="mt-4">
        <SpaceFilterBar
          :model-value="filters"
          mode="mine"
          :loading="loading"
          @update:model-value="onFiltersUpdate"
        />
      </div>

      <!-- Error: banner + explicit retry (AlertBanner has no action slot). -->
      <div v-if="error" class="mt-4 space-y-3">
        <AlertBanner :message="error" />
        <button type="button" class="btn-outline px-4 py-2 text-sm" @click="loadSpaces">
          <AppIcon name="refresh" class="h-4 w-4" />
          Try again
        </button>
      </div>

      <!-- Loading: skeleton ROWS, so the layout doesn't jump when data lands. -->
      <div v-else-if="loading && !loadedOnce" class="mt-4 space-y-2.5" aria-hidden="true">
        <div v-for="n in 4" :key="n" class="skeleton h-[5.25rem] rounded-xl2" />
      </div>

      <!-- Empty #1: filters matched nothing (the user HAS spaces). -->
      <div
        v-else-if="spaces.length === 0 && filtersActive"
        class="mt-4 flex flex-col items-center rounded-xl2 border border-dashed border-line px-6 py-12 text-center"
      >
        <span class="grid h-11 w-11 place-items-center rounded-xl2 bg-surface-strong text-ink-muted">
          <AppIcon name="search" class="h-5 w-5" />
        </span>
        <!-- Same scale + voice as Discover's "no match" state (plan 08 §3). -->
        <h3 class="mt-4 text-base font-semibold text-ink">No spaces match</h3>
        <p class="mt-1.5 max-w-sm text-sm text-ink-muted">
          Try a shorter or different search term, or widen the filters.
        </p>
        <button type="button" class="btn-ghost mt-5 px-5 py-2.5 text-sm" @click="clearFilters">
          <AppIcon name="close" class="h-4 w-4" />
          Clear filters
        </button>
      </div>

      <!-- Empty #2: genuinely no spaces yet -> onboarding. -->
      <div
        v-else-if="spaces.length === 0"
        class="mt-4 flex flex-col items-center rounded-2xl border border-line bg-surface/60 px-6 py-14 text-center"
      >
        <span class="grid h-14 w-14 place-items-center rounded-xl2 bg-accent/12 text-accent-ink">
          <AppIcon name="layers" class="h-7 w-7" />
        </span>
        <h3 class="mt-5 font-display text-xl font-semibold text-ink">Create your first space</h3>
        <p class="mt-2 max-w-md text-sm leading-relaxed text-ink-muted">
          A Space is where your group keeps its materials, chats with them, and studies together.
          Create one to get started — or open an invite link a friend shared with you.
        </p>
        <div class="mt-7 flex flex-wrap items-center justify-center gap-3">
          <button
            type="button"
            class="btn-primary px-5 py-2.5 text-sm"
            @click="showNewSpace = true"
          >
            <AppIcon name="plus" class="h-4 w-4" />
            Create a space
          </button>
          <RouterLink to="/library" class="btn-outline px-5 py-2.5 text-sm">
            <AppIcon name="compass" class="h-4 w-4" />
            Discover spaces
          </RouterLink>
        </div>
      </div>

      <!-- The list. `SpaceRow` is the shared C5 component — Discover uses it too. -->
      <ul v-else class="mt-4 space-y-2.5" :aria-busy="loading">
        <li v-for="space in spaces" :key="space.id">
          <SpaceRow :space="space" variant="mine">
            <template #actions="{ space: s }">
              <div class="flex items-center gap-1.5">
                <RouterLink
                  v-if="spaceRoute(s)"
                  :to="spaceRoute(s)!"
                  class="btn-outline px-3 py-1.5 text-sm"
                >
                  Open
                </RouterLink>

                <!-- Secondary actions: inline from `sm`, overflow menu below. -->
                <RouterLink
                  v-if="chatRoute(s)"
                  :to="chatRoute(s)!"
                  class="btn-ghost hidden px-3 py-1.5 text-sm sm:inline-flex"
                >
                  Chat
                </RouterLink>
                <RouterLink
                  v-if="spaceRoute(s, 'learn')"
                  :to="spaceRoute(s, 'learn')!"
                  class="btn-ghost hidden px-3 py-1.5 text-sm sm:inline-flex"
                >
                  Learn
                </RouterLink>

                <details v-if="chatRoute(s)" class="relative sm:hidden">
                  <summary
                    class="btn-ghost list-none px-2 py-1.5 text-sm [&::-webkit-details-marker]:hidden"
                    :aria-label="`More actions for ${s.name}`"
                  >
                    <AppIcon name="dots" class="h-4 w-4" />
                  </summary>
                  <div
                    class="absolute right-0 z-20 mt-1 w-36 overflow-hidden rounded-xl2 border border-line bg-surface py-1 shadow-elevated"
                  >
                    <RouterLink
                      :to="chatRoute(s)!"
                      class="block px-3 py-2 text-sm text-ink-soft hover:bg-surface-hover hover:text-ink"
                    >
                      Chat
                    </RouterLink>
                    <RouterLink
                      :to="spaceRoute(s, 'learn')!"
                      class="block px-3 py-2 text-sm text-ink-soft hover:bg-surface-hover hover:text-ink"
                    >
                      Learn
                    </RouterLink>
                  </div>
                </details>
              </div>
            </template>
          </SpaceRow>
        </li>
      </ul>
    </section>

    <!-- =================== 3. Recent conversations ================= -->
    <section v-if="recentConversations.length" aria-labelledby="recent-chats-heading">
      <div class="flex items-center justify-between gap-3">
        <h2 id="recent-chats-heading" class="font-display text-lg font-semibold text-ink">
          Recent conversations
        </h2>
        <RouterLink
          to="/chat"
          class="inline-flex items-center gap-1 rounded text-sm font-medium text-accent-ink transition-colors hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
        >
          Open chat
          <AppIcon name="arrow-right" class="h-4 w-4" />
        </RouterLink>
      </div>

      <ul class="mt-4 space-y-2">
        <li v-for="conv in recentConversations" :key="conv.id">
          <RouterLink :to="conversationLink(conv)" class="row-card group flex items-center gap-3 px-4 py-3">
            <span class="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-accent/12 text-accent-ink">
              <AppIcon name="chat" class="h-4 w-4" />
            </span>
            <span class="min-w-0 flex-1">
              <span class="block truncate text-sm font-medium text-ink group-hover:text-accent-ink">
                {{ conv.title || 'Untitled chat' }}
              </span>
              <span class="mt-0.5 flex items-center gap-1.5 text-xs text-ink-muted">
                <AppIcon name="book" class="h-3.5 w-3.5 shrink-0 text-ink-faint" />
                <span class="min-w-0 truncate">{{ conv.subject_name }}</span>
              </span>
            </span>
            <span class="shrink-0 text-xs text-ink-faint">{{ relativeTime(conv.updated_at) }}</span>
          </RouterLink>
        </li>
      </ul>
    </section>

    <NewSubjectModal
      v-if="showNewSpace"
      @close="showNewSpace = false"
      @created="onSpaceCreated"
    />
  </div>
</template>
