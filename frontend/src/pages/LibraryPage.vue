<script setup lang="ts">
/**
 * Knowledge Library — the hub for every Space (Subject) the user can chat with.
 *
 * Data comes from two endpoints, merged + deduped client-side (an owned-public
 * space appears in both):
 *   - subjectsApi.list()       -> the user's OWNED + SUBSCRIBED spaces.
 *   - subjectsApi.listPublic() -> ALL public spaces (carries is_owner /
 *                                 is_subscribed so we can label them).
 *
 * The merged list is filtered/sorted entirely client-side (see librarySpaces.ts)
 * via the search/visibility/membership/has-docs/sort toolbar, then split into
 * three presentational groups (private / public / community), each using ONE
 * shared card. Cards are clickable → open the space in chat; the per-card action
 * buttons (publish/unpublish/add/remove) stop propagation. Publishing is open to
 * every owner (DECISIONS D2); publish + unpublish are wrapped in a consequence
 * ConfirmModal, and action outcomes surface as toasts.
 */
import { ref, reactive, computed, onMounted } from 'vue'
import { subjectsApi } from '@/api/services'
import { ApiError } from '@/api/client'
import { useToast } from '@/composables/useToast'
import type { Subject } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import ConfirmModal from '@/components/ui/ConfirmModal.vue'
import LibrarySubjectCard from '@/components/home/LibrarySubjectCard.vue'
import SpaceFilters from '@/components/home/SpaceFilters.vue'
import NewSubjectModal from '@/components/home/NewSubjectModal.vue'
import {
  DEFAULT_FILTERS,
  mergeSpaces,
  applyFilters,
  groupSpaces,
  hasActiveFilters,
  type SpaceFilterState,
} from '@/components/home/librarySpaces'

const toast = useToast()

/** The user's owned + subscribed spaces (GET /subjects/). */
const mySubjects = ref<Subject[]>([])
/** All public spaces (GET /subjects/public). */
const publicSubjects = ref<Subject[]>([])

const loading = ref(true)
const loadError = ref('')

// Ids of spaces whose add/remove request is currently in flight.
const pendingIds = ref<Set<number>>(new Set())
const isPending = (id: number) => pendingIds.value.has(id)

// Client-side search/filter/sort state, bound to <SpaceFilters>.
const filters = reactive<SpaceFilterState>({ ...DEFAULT_FILTERS })

// "New space" modal.
const showCreate = ref(false)

// Publish / unpublish consequence confirmation.
const confirmState = ref<{ type: 'publish' | 'unpublish'; subject: Subject } | null>(null)
const confirmLoading = ref(false)
const confirmError = ref('')

// --- Derived, filtered views ---------------------------------------------- //
const allSpaces = computed(() => mergeSpaces(mySubjects.value, publicSubjects.value))
const filteredSpaces = computed(() => applyFilters(allSpaces.value, filters))
const groups = computed(() => groupSpaces(filteredSpaces.value))
const totalCount = computed(() => allSpaces.value.length)
const shownCount = computed(() => filteredSpaces.value.length)
const hasAnySpaces = computed(() => totalCount.value > 0)
const filtersActive = computed(() => hasActiveFilters(filters))
/** Community spaces the user has added (across the unfiltered list). */
const addedCount = computed(
  () => allSpaces.value.filter((s) => !s.is_owner && s.is_subscribed).length,
)

const confirmMessage = computed(() => {
  if (!confirmState.value) return ''
  const n = confirmState.value.subject.name
  return confirmState.value.type === 'publish'
    ? `Publishing “${n}” makes it discoverable by everyone in the community. Documents you keep as “Only me” stay private. You can make it private again anytime.`
    : `“${n}” will no longer be discoverable by the community. People who already added it keep their access. You can publish it again anytime.`
})

// --- Loading -------------------------------------------------------------- //
async function loadAll() {
  loading.value = true
  loadError.value = ''
  try {
    const [mine, pub] = await Promise.all([
      subjectsApi.list(),
      subjectsApi.listPublic(),
    ])
    mySubjects.value = mine.subjects
    publicSubjects.value = pub.subjects
  } catch (e) {
    console.error('Failed to load library:', e)
    loadError.value =
      e instanceof ApiError ? e.message : 'Could not load your library. Please try again.'
  } finally {
    loading.value = false
  }
}

onMounted(loadAll)

/**
 * Re-fetch both lists WITHOUT toggling the full-page skeleton, so a single
 * action doesn't blank the page. Keeps every group in sync after a mutation.
 */
async function refresh() {
  const [mine, pub] = await Promise.all([
    subjectsApi.list(),
    subjectsApi.listPublic(),
  ])
  mySubjects.value = mine.subjects
  publicSubjects.value = pub.subjects
}

function setPending(id: number, on: boolean) {
  const next = new Set(pendingIds.value)
  if (on) next.add(id)
  else next.delete(id)
  pendingIds.value = next
}

// --- Publish / unpublish (confirm-backed) --------------------------------- //
function requestPublish(subject: Subject) {
  confirmError.value = ''
  confirmState.value = { type: 'publish', subject }
}
function requestUnpublish(subject: Subject) {
  confirmError.value = ''
  confirmState.value = { type: 'unpublish', subject }
}
function cancelConfirm() {
  if (confirmLoading.value) return
  confirmState.value = null
  confirmError.value = ''
}

async function onConfirm() {
  if (!confirmState.value) return
  const { type, subject } = confirmState.value
  confirmLoading.value = true
  confirmError.value = ''
  try {
    if (type === 'publish') {
      await subjectsApi.makePublic(subject.id)
      toast.success(`Published “${subject.name}” to the community`)
    } else {
      await subjectsApi.makePrivate(subject.id)
      toast.success(`“${subject.name}” is now private`)
    }
    await refresh()
    confirmState.value = null
  } catch (e) {
    // Keep the dialog open and show the reason inline so the user can retry.
    confirmError.value =
      e instanceof ApiError
        ? e.message
        : `Couldn't update “${subject.name}”. Please try again.`
  } finally {
    confirmLoading.value = false
  }
}

// --- Add / remove community spaces (toast outcomes) ----------------------- //
async function subscribe(subject: Subject) {
  if (isPending(subject.id) || subject.is_subscribed) return
  setPending(subject.id, true)
  try {
    await subjectsApi.subscribe(subject.id)
    await refresh()
    toast.success(`Added “${subject.name}” to your library`)
  } catch (e) {
    toast.error(
      e instanceof ApiError ? e.message : `Couldn't add “${subject.name}”.`,
    )
  } finally {
    setPending(subject.id, false)
  }
}

async function unsubscribe(subject: Subject) {
  if (isPending(subject.id) || !subject.is_subscribed) return
  setPending(subject.id, true)
  try {
    await subjectsApi.unsubscribe(subject.id)
    await refresh()
    toast.success(`Removed “${subject.name}” from your library`)
  } catch (e) {
    toast.error(
      e instanceof ApiError ? e.message : `Couldn't remove “${subject.name}”.`,
    )
  } finally {
    setPending(subject.id, false)
  }
}

// --- Create --------------------------------------------------------------- //
async function onCreated(subject: Subject) {
  showCreate.value = false
  toast.success(`Created “${subject.name}”`)
  await refresh()
}

function clearFilters() {
  Object.assign(filters, {
    search: DEFAULT_FILTERS.search,
    visibility: DEFAULT_FILTERS.visibility,
    membership: DEFAULT_FILTERS.membership,
    hasDocuments: DEFAULT_FILTERS.hasDocuments,
  })
}
</script>

<template>
  <div class="animate-fade-in">
    <!-- ============================ HEADER ============================ -->
    <section class="mx-auto max-w-3xl text-center">
      <span class="eyebrow mb-5 justify-center">
        <AppIcon name="layers" class="h-3.5 w-3.5" />
        Knowledge library
      </span>
      <h1 class="text-3xl font-extrabold leading-tight tracking-tight text-ink sm:text-5xl">
        Your <span class="text-gradient">knowledge library</span>
      </h1>
      <p class="mx-auto mt-5 max-w-xl text-lg leading-relaxed text-ink-soft">
        Every space you own or follow, in one place. Keep spaces private, publish them for the
        whole community, or add spaces others have shared — all ready to chat with.
      </p>
      <button
        type="button"
        class="btn-primary mx-auto mt-8 px-5 py-2.5 text-sm"
        @click="showCreate = true"
      >
        <AppIcon name="plus" class="h-4 w-4" />
        New space
      </button>
    </section>

    <!-- ============================ CONTENT ============================ -->
    <section class="mx-auto mt-12 max-w-6xl">
      <!-- Load error -->
      <div v-if="loadError" class="card flex flex-col items-center px-6 py-16 text-center">
        <span
          class="grid h-14 w-14 place-items-center rounded-2xl border border-danger/40 bg-danger/10 text-danger"
        >
          <AppIcon name="alert" class="h-7 w-7" />
        </span>
        <h3 class="mt-5 text-lg font-semibold text-ink">Couldn't load your library</h3>
        <p class="mt-2 max-w-sm text-sm text-ink-muted">{{ loadError }}</p>
        <button type="button" class="btn-primary mt-6 px-5 py-2.5 text-sm" @click="loadAll">
          <AppIcon name="spinner" class="h-4 w-4" />
          Try again
        </button>
      </div>

      <!-- Loading skeletons -->
      <div v-else-if="loading" class="space-y-10">
        <div class="h-24 animate-pulse rounded-2xl border border-line bg-surface/60" />
        <div v-for="block in 2" :key="block">
          <div class="mb-6 h-6 w-56 animate-pulse rounded-lg bg-surface/70" />
          <div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <div
              v-for="n in 3"
              :key="n"
              class="h-48 animate-pulse rounded-2xl border border-line bg-surface/60"
            />
          </div>
        </div>
      </div>

      <!-- Empty library (no spaces at all) -->
      <div
        v-else-if="!hasAnySpaces"
        class="card flex flex-col items-center px-6 py-16 text-center"
      >
        <span
          class="grid h-14 w-14 place-items-center rounded-2xl border border-line bg-surface-strong text-accent-soft"
        >
          <AppIcon name="layers" class="h-7 w-7" />
        </span>
        <h3 class="mt-5 text-lg font-semibold text-ink">Your library is empty</h3>
        <p class="mt-2 max-w-sm text-sm text-ink-muted">
          Create your first space, add materials, and start chatting with them. You can publish a
          space to the community whenever you're ready.
        </p>
        <button type="button" class="btn-primary mt-6 px-5 py-2.5 text-sm" @click="showCreate = true">
          <AppIcon name="plus" class="h-4 w-4" />
          Create your first space
        </button>
      </div>

      <!-- Loaded: toolbar + grouped sections -->
      <div v-else class="space-y-8">
        <SpaceFilters
          v-model:search="filters.search"
          v-model:visibility="filters.visibility"
          v-model:membership="filters.membership"
          v-model:hasDocuments="filters.hasDocuments"
          v-model:sort="filters.sort"
          :total="totalCount"
          :shown="shownCount"
        />

        <!-- No matches for the current filters -->
        <div
          v-if="shownCount === 0"
          class="card flex flex-col items-center px-6 py-14 text-center"
        >
          <span
            class="grid h-12 w-12 place-items-center rounded-2xl border border-line bg-surface-strong text-ink-muted"
          >
            <AppIcon name="search" class="h-6 w-6" />
          </span>
          <h3 class="mt-4 text-base font-semibold text-ink">No spaces match your filters</h3>
          <p class="mt-1.5 max-w-sm text-sm text-ink-muted">
            Try a different search or clear the filters to see everything again.
          </p>
          <button
            v-if="filtersActive"
            type="button"
            class="btn-ghost mt-5 px-5 py-2.5 text-sm"
            @click="clearFilters"
          >
            <AppIcon name="close" class="h-4 w-4" />
            Clear filters
          </button>
        </div>

        <template v-else>
          <!-- ===================== PRIVATE (owned) ===================== -->
          <section v-if="groups.privateOwned.length > 0">
            <header class="mb-5">
              <h2 class="flex items-center gap-2 text-xl font-bold tracking-tight text-ink sm:text-2xl">
                <AppIcon name="lock" class="h-5 w-5 text-accent-soft" />
                Your private spaces
                <span
                  class="rounded-full border border-line bg-surface-soft px-2 py-0.5 text-xs font-semibold text-ink-muted"
                >
                  {{ groups.privateOwned.length }}
                </span>
              </h2>
              <p class="mt-1.5 text-sm text-ink-muted">
                Only you and members you add can see these. Publish one to share it with the community.
              </p>
            </header>
            <div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <LibrarySubjectCard
                v-for="subject in groups.privateOwned"
                :key="subject.id"
                :subject="subject"
                badge="private"
              >
                <template #actions>
                  <button
                    type="button"
                    class="btn-primary w-full justify-center px-3 py-2 text-sm"
                    @click="requestPublish(subject)"
                  >
                    <AppIcon name="globe" class="h-4 w-4" />
                    Make public
                  </button>
                </template>
              </LibrarySubjectCard>
            </div>
          </section>

          <!-- ===================== PUBLIC (owned) ===================== -->
          <section v-if="groups.publicOwned.length > 0">
            <header class="mb-5">
              <h2 class="flex items-center gap-2 text-xl font-bold tracking-tight text-ink sm:text-2xl">
                <AppIcon name="globe" class="h-5 w-5 text-accent-soft" />
                Your public spaces
                <span
                  class="rounded-full border border-line bg-surface-soft px-2 py-0.5 text-xs font-semibold text-ink-muted"
                >
                  {{ groups.publicOwned.length }}
                </span>
              </h2>
              <p class="mt-1.5 text-sm text-ink-muted">
                Shared with everyone in the community. Make one private to remove it from discovery.
              </p>
            </header>
            <div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <LibrarySubjectCard
                v-for="subject in groups.publicOwned"
                :key="subject.id"
                :subject="subject"
                badge="public"
              >
                <template #actions>
                  <button
                    type="button"
                    class="btn-ghost w-full justify-center px-3 py-2 text-sm"
                    @click="requestUnpublish(subject)"
                  >
                    <AppIcon name="lock" class="h-4 w-4" />
                    Make private
                  </button>
                </template>
              </LibrarySubjectCard>
            </div>
          </section>

          <!-- ===================== COMMUNITY ===================== -->
          <section v-if="groups.community.length > 0">
            <header class="mb-5 flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 class="flex items-center gap-2 text-xl font-bold tracking-tight text-ink sm:text-2xl">
                  <AppIcon name="compass" class="h-5 w-5 text-accent-soft" />
                  Community spaces
                  <span
                    class="rounded-full border border-line bg-surface-soft px-2 py-0.5 text-xs font-semibold text-ink-muted"
                  >
                    {{ groups.community.length }}
                  </span>
                </h2>
                <p class="mt-1.5 text-sm text-ink-muted">
                  Spaces others have published. Add the ones you want to your library.
                </p>
              </div>
              <span v-if="addedCount > 0" class="text-sm text-ink-muted">
                {{ addedCount }} added
              </span>
            </header>
            <div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <LibrarySubjectCard
                v-for="subject in groups.community"
                :key="subject.id"
                :subject="subject"
                badge="public"
              >
                <template #actions>
                  <!-- Added: badge + Remove -->
                  <template v-if="subject.is_subscribed">
                    <span
                      class="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-success/40 bg-success/10 px-3 py-2 text-sm font-medium text-success"
                    >
                      <AppIcon name="check" class="h-4 w-4" />
                      Added
                    </span>
                    <button
                      type="button"
                      class="btn-ghost shrink-0 px-3 py-2 text-sm"
                      :disabled="isPending(subject.id)"
                      @click="unsubscribe(subject)"
                    >
                      <AppIcon
                        v-if="isPending(subject.id)"
                        name="spinner"
                        class="h-4 w-4 animate-spin"
                      />
                      <AppIcon v-else name="trash" class="h-4 w-4" />
                      Remove
                    </button>
                  </template>

                  <!-- Default: add to my library -->
                  <button
                    v-else
                    type="button"
                    class="btn-primary w-full justify-center px-3 py-2 text-sm"
                    :disabled="isPending(subject.id)"
                    @click="subscribe(subject)"
                  >
                    <AppIcon
                      v-if="isPending(subject.id)"
                      name="spinner"
                      class="h-4 w-4 animate-spin"
                    />
                    <AppIcon v-else name="plus" class="h-4 w-4" />
                    {{ isPending(subject.id) ? 'Adding…' : 'Add to my library' }}
                  </button>
                </template>
              </LibrarySubjectCard>
            </div>
          </section>
        </template>
      </div>
    </section>

    <!-- New space modal -->
    <NewSubjectModal v-if="showCreate" @close="showCreate = false" @created="onCreated" />

    <!-- Publish / unpublish consequence confirmation -->
    <ConfirmModal
      v-if="confirmState"
      :title="confirmState.type === 'publish' ? 'Publish to the community?' : 'Make this space private?'"
      :message="confirmMessage"
      :confirm-label="confirmState.type === 'publish' ? 'Publish' : 'Make private'"
      :loading="confirmLoading"
      :error="confirmError"
      @confirm="onConfirm"
      @cancel="cancelConfirm"
    />
  </div>
</template>
