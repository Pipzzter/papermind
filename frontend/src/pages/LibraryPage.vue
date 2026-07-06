<script setup lang="ts">
/**
 * Knowledge Library
 *
 * A personal hub for everything the user can chat with, split into three
 * stacked sections:
 *
 *   1. "Your private knowledge"  — owned & not public.  Action: Make public.
 *   2. "Your public knowledge"   — owned & published.   Action: Make private.
 *   3. "Public knowledge"        — community subjects owned by others.
 *                                  Action: Add to my knowledge / Added + Remove.
 *
 * Data comes from two endpoints:
 *   - subjectsApi.list()       -> the user's OWNED + SUBSCRIBED subjects.
 *   - subjectsApi.listPublic() -> ALL public subjects (carries is_owner /
 *                                 is_subscribed so we can filter the community).
 *
 * Sections 1 & 2 partition `list()` by (is_owner && is_global); section 3 is the
 * non-owned slice of `listPublic()`. Mutations (make public/private, subscribe,
 * unsubscribe) re-fetch BOTH lists so items move between sections consistently —
 * e.g. publishing a private subject moves it from section 1 to section 2 and
 * makes it visible to the community. Per-card pending state disables the card's
 * buttons (with a spinner) while its request is in flight; errors surface in a
 * non-blocking banner.
 */
import { ref, onMounted, computed } from 'vue'
import { subjectsApi } from '@/api/services'
import { ApiError } from '@/api/client'
import type { Subject } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import AlertBanner from '@/components/ui/AlertBanner.vue'

/** The user's owned + subscribed subjects (GET /subjects/). */
const mySubjects = ref<Subject[]>([])
/** All public subjects (GET /subjects/public). */
const publicSubjects = ref<Subject[]>([])

const loading = ref(true)
const loadError = ref('')

// Ids of subjects whose action request is currently in flight.
const pendingIds = ref<Set<number>>(new Set())
// Non-blocking error from the most recent action attempt.
const actionError = ref('')

const isPending = (id: number) => pendingIds.value.has(id)

// SECTION 1: owned, kept private.
const privateOwned = computed(() =>
  mySubjects.value.filter((s) => s.is_owner && !s.is_global),
)
// SECTION 2: owned, published to the community.
const publicOwned = computed(() =>
  mySubjects.value.filter((s) => s.is_owner && s.is_global),
)
// SECTION 3: public subjects owned by someone else (the community).
const community = computed(() =>
  publicSubjects.value.filter((s) => !s.is_owner),
)
// Count of community subjects the user has added.
const addedCount = computed(
  () => community.value.filter((s) => s.is_subscribed).length,
)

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

function setPending(id: number, on: boolean) {
  // Replace the Set so Vue reactivity picks up the change.
  const next = new Set(pendingIds.value)
  if (on) next.add(id)
  else next.delete(id)
  pendingIds.value = next
}

/**
 * Re-fetch both lists WITHOUT toggling the full-page loading skeleton, so a
 * single card's action doesn't blank the whole page. Keeps every section in
 * sync after a mutation.
 */
async function refresh() {
  const [mine, pub] = await Promise.all([
    subjectsApi.list(),
    subjectsApi.listPublic(),
  ])
  mySubjects.value = mine.subjects
  publicSubjects.value = pub.subjects
}

async function makePublic(subject: Subject) {
  if (isPending(subject.id)) return
  actionError.value = ''
  setPending(subject.id, true)
  try {
    await subjectsApi.makePublic(subject.id)
    await refresh()
  } catch (e) {
    console.error('Make public failed:', e)
    actionError.value =
      e instanceof ApiError ? e.message : `Couldn't publish “${subject.name}”. Please try again.`
  } finally {
    setPending(subject.id, false)
  }
}

async function makePrivate(subject: Subject) {
  if (isPending(subject.id)) return
  actionError.value = ''
  setPending(subject.id, true)
  try {
    await subjectsApi.makePrivate(subject.id)
    await refresh()
  } catch (e) {
    console.error('Make private failed:', e)
    actionError.value =
      e instanceof ApiError ? e.message : `Couldn't make “${subject.name}” private. Please try again.`
  } finally {
    setPending(subject.id, false)
  }
}

async function subscribe(subject: Subject) {
  if (isPending(subject.id) || subject.is_subscribed) return
  actionError.value = ''
  setPending(subject.id, true)
  try {
    await subjectsApi.subscribe(subject.id)
    await refresh()
  } catch (e) {
    console.error('Subscribe failed:', e)
    actionError.value =
      e instanceof ApiError ? e.message : `Couldn't add “${subject.name}”. Please try again.`
  } finally {
    setPending(subject.id, false)
  }
}

async function unsubscribe(subject: Subject) {
  if (isPending(subject.id) || !subject.is_subscribed) return
  actionError.value = ''
  setPending(subject.id, true)
  try {
    await subjectsApi.unsubscribe(subject.id)
    await refresh()
  } catch (e) {
    console.error('Unsubscribe failed:', e)
    actionError.value =
      e instanceof ApiError ? e.message : `Couldn't remove “${subject.name}”. Please try again.`
  } finally {
    setPending(subject.id, false)
  }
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
        Manage what you keep private, publish subjects for the community, and add shared knowledge
        from others — all in one place. Everything here is ready to chat with.
      </p>
    </section>

    <!-- ============================ CONTENT ============================ -->
    <section class="mx-auto mt-14 max-w-6xl">
      <!-- Action error (non-blocking) -->
      <AlertBanner v-if="actionError" :message="actionError" variant="error" class="mb-6" />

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
      <div v-else-if="loading" class="space-y-12">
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

      <!-- Sections -->
      <div v-else class="space-y-14">
        <!-- ===================== SECTION 1: PRIVATE ===================== -->
        <section>
          <header class="mb-6 flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 class="flex items-center gap-2 text-xl font-bold tracking-tight text-ink sm:text-2xl">
                <AppIcon name="lock" class="h-5 w-5 text-accent-soft" />
                Your private knowledge
                <span
                  class="rounded-full border border-line bg-surface-soft px-2 py-0.5 text-xs font-semibold text-ink-muted"
                >
                  {{ privateOwned.length }}
                </span>
              </h2>
              <p class="mt-1.5 text-sm text-ink-muted">
                Subjects only you can see. Publish one to share it with the community.
              </p>
            </div>
          </header>

          <div v-if="privateOwned.length > 0" class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <article
              v-for="subject in privateOwned"
              :key="subject.id"
              class="group relative flex flex-col overflow-hidden rounded-2xl border border-line bg-surface p-5 shadow-soft transition-colors hover:border-accent/45"
            >
              <div class="flex items-start justify-between gap-3">
                <span class="grid h-11 w-11 place-items-center rounded-xl border border-line bg-surface-strong text-accent-soft">
                  <AppIcon name="book" class="h-5 w-5" />
                </span>
                <span
                  class="inline-flex items-center gap-1 rounded-full border border-line bg-surface-soft px-2.5 py-1 text-[0.7rem] font-medium text-ink-soft"
                  title="Only visible to you"
                >
                  <AppIcon name="lock" class="h-3 w-3" />
                  Private
                </span>
              </div>

              <h3 class="mt-4 font-semibold text-ink">{{ subject.name }}</h3>
              <p v-if="subject.description" class="mt-2 line-clamp-2 text-sm text-ink-muted">
                {{ subject.description }}
              </p>

              <div class="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-ink-muted">
                <span class="inline-flex items-center gap-1.5">
                  <AppIcon name="document" class="h-3.5 w-3.5" />
                  {{ subject.document_count }} document{{ subject.document_count === 1 ? '' : 's' }}
                </span>
                <span class="inline-flex items-center gap-1.5">
                  <AppIcon name="users" class="h-3.5 w-3.5" />
                  {{ subject.member_count }} member{{ subject.member_count === 1 ? '' : 's' }}
                </span>
              </div>

              <div class="mt-5 flex items-center gap-2 border-t border-line pt-4">
                <button
                  type="button"
                  class="btn-primary w-full justify-center px-3 py-2 text-sm"
                  :disabled="isPending(subject.id)"
                  @click="makePublic(subject)"
                >
                  <AppIcon v-if="isPending(subject.id)" name="spinner" class="h-4 w-4 animate-spin" />
                  <AppIcon v-else name="globe" class="h-4 w-4" />
                  {{ isPending(subject.id) ? 'Publishing…' : 'Make public' }}
                </button>
              </div>
            </article>
          </div>

          <!-- Empty state -->
          <div
            v-else
            class="card flex flex-col items-center px-6 py-12 text-center"
          >
            <span class="grid h-12 w-12 place-items-center rounded-2xl border border-line bg-surface-strong text-ink-muted">
              <AppIcon name="lock" class="h-6 w-6" />
            </span>
            <h3 class="mt-4 text-base font-semibold text-ink">You have no private subjects yet</h3>
            <p class="mt-1.5 max-w-sm text-sm text-ink-muted">
              Create a subject and upload PDFs to start building your private knowledge.
            </p>
            <RouterLink to="/chat" class="btn-ghost mt-5 px-5 py-2.5 text-sm">
              <AppIcon name="plus" class="h-4 w-4" />
              Create a subject
            </RouterLink>
          </div>
        </section>

        <!-- ===================== SECTION 2: PUBLIC (OWNED) ===================== -->
        <section>
          <header class="mb-6 flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 class="flex items-center gap-2 text-xl font-bold tracking-tight text-ink sm:text-2xl">
                <AppIcon name="globe" class="h-5 w-5 text-accent-soft" />
                Your public knowledge
                <span
                  class="rounded-full border border-line bg-surface-soft px-2 py-0.5 text-xs font-semibold text-ink-muted"
                >
                  {{ publicOwned.length }}
                </span>
              </h2>
              <p class="mt-1.5 text-sm text-ink-muted">
                Subjects you've shared with everyone. Make one private to remove it from the community.
              </p>
            </div>
          </header>

          <div v-if="publicOwned.length > 0" class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <article
              v-for="subject in publicOwned"
              :key="subject.id"
              class="group relative flex flex-col overflow-hidden rounded-2xl border border-line bg-surface p-5 shadow-soft transition-colors hover:border-accent/45"
            >
              <div class="flex items-start justify-between gap-3">
                <span class="grid h-11 w-11 place-items-center rounded-xl border border-line bg-surface-strong text-accent-soft">
                  <AppIcon name="book" class="h-5 w-5" />
                </span>
                <span
                  class="inline-flex items-center gap-1 rounded-full border border-accent/30 bg-accent/10 px-2.5 py-1 text-[0.7rem] font-medium text-accent-ink"
                  title="Visible to everyone"
                >
                  <AppIcon name="globe" class="h-3 w-3" />
                  Public
                </span>
              </div>

              <h3 class="mt-4 font-semibold text-ink">{{ subject.name }}</h3>
              <p v-if="subject.description" class="mt-2 line-clamp-2 text-sm text-ink-muted">
                {{ subject.description }}
              </p>

              <div class="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-ink-muted">
                <span class="inline-flex items-center gap-1.5">
                  <AppIcon name="document" class="h-3.5 w-3.5" />
                  {{ subject.document_count }} document{{ subject.document_count === 1 ? '' : 's' }}
                </span>
                <span class="inline-flex items-center gap-1.5">
                  <AppIcon name="users" class="h-3.5 w-3.5" />
                  {{ subject.member_count }} member{{ subject.member_count === 1 ? '' : 's' }}
                </span>
              </div>

              <div class="mt-5 flex items-center gap-2 border-t border-line pt-4">
                <button
                  type="button"
                  class="btn-ghost w-full justify-center px-3 py-2 text-sm"
                  :disabled="isPending(subject.id)"
                  @click="makePrivate(subject)"
                >
                  <AppIcon v-if="isPending(subject.id)" name="spinner" class="h-4 w-4 animate-spin" />
                  <AppIcon v-else name="lock" class="h-4 w-4" />
                  {{ isPending(subject.id) ? 'Updating…' : 'Make private' }}
                </button>
              </div>
            </article>
          </div>

          <!-- Empty state -->
          <div
            v-else
            class="card flex flex-col items-center px-6 py-12 text-center"
          >
            <span class="grid h-12 w-12 place-items-center rounded-2xl border border-line bg-surface-strong text-ink-muted">
              <AppIcon name="globe" class="h-6 w-6" />
            </span>
            <h3 class="mt-4 text-base font-semibold text-ink">You haven't published anything yet</h3>
            <p class="mt-1.5 max-w-sm text-sm text-ink-muted">
              Use “Make public” on a private subject above to share it with the community.
            </p>
          </div>
        </section>

        <!-- ===================== SECTION 3: COMMUNITY ===================== -->
        <section>
          <header class="mb-6 flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 class="flex items-center gap-2 text-xl font-bold tracking-tight text-ink sm:text-2xl">
                <AppIcon name="compass" class="h-5 w-5 text-accent-soft" />
                Public knowledge
                <span
                  class="rounded-full border border-line bg-surface-soft px-2 py-0.5 text-xs font-semibold text-ink-muted"
                >
                  {{ community.length }}
                </span>
              </h2>
              <p class="mt-1.5 text-sm text-ink-muted">
                Subjects shared by the community. Add the ones you want to your own knowledge.
              </p>
            </div>
            <span v-if="addedCount > 0" class="text-sm text-ink-muted">
              {{ addedCount }} in your knowledge
            </span>
          </header>

          <div v-if="community.length > 0" class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <article
              v-for="subject in community"
              :key="subject.id"
              class="group relative flex flex-col overflow-hidden rounded-2xl border border-line bg-surface p-5 shadow-soft transition-colors hover:border-accent/45"
            >
              <div class="flex items-start justify-between gap-3">
                <span class="grid h-11 w-11 place-items-center rounded-xl border border-line bg-surface-strong text-accent-soft">
                  <AppIcon name="book" class="h-5 w-5" />
                </span>
                <span
                  class="inline-flex items-center gap-1 rounded-full border border-accent/30 bg-accent/10 px-2.5 py-1 text-[0.7rem] font-medium text-accent-ink"
                  title="Visible to everyone"
                >
                  <AppIcon name="globe" class="h-3 w-3" />
                  Public
                </span>
              </div>

              <h3 class="mt-4 font-semibold text-ink">{{ subject.name }}</h3>
              <p v-if="subject.description" class="mt-2 line-clamp-2 text-sm text-ink-muted">
                {{ subject.description }}
              </p>

              <div class="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-ink-muted">
                <span class="inline-flex items-center gap-1.5">
                  <AppIcon name="document" class="h-3.5 w-3.5" />
                  {{ subject.document_count }} document{{ subject.document_count === 1 ? '' : 's' }}
                </span>
                <span class="inline-flex items-center gap-1.5">
                  <AppIcon name="users" class="h-3.5 w-3.5" />
                  {{ subject.member_count }} member{{ subject.member_count === 1 ? '' : 's' }}
                </span>
              </div>

              <div class="mt-5 flex items-center gap-2 border-t border-line pt-4">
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
                    <AppIcon v-if="isPending(subject.id)" name="spinner" class="h-4 w-4 animate-spin" />
                    <AppIcon v-else name="trash" class="h-4 w-4" />
                    Remove
                  </button>
                </template>

                <!-- Default: add to my knowledge -->
                <button
                  v-else
                  type="button"
                  class="btn-primary w-full justify-center px-3 py-2 text-sm"
                  :disabled="isPending(subject.id)"
                  @click="subscribe(subject)"
                >
                  <AppIcon v-if="isPending(subject.id)" name="spinner" class="h-4 w-4 animate-spin" />
                  <AppIcon v-else name="plus" class="h-4 w-4" />
                  {{ isPending(subject.id) ? 'Adding…' : 'Add to my knowledge' }}
                </button>
              </div>
            </article>
          </div>

          <!-- Empty state -->
          <div
            v-else
            class="card flex flex-col items-center px-6 py-12 text-center"
          >
            <span class="grid h-12 w-12 place-items-center rounded-2xl border border-line bg-surface-strong text-ink-muted">
              <AppIcon name="globe" class="h-6 w-6" />
            </span>
            <h3 class="mt-4 text-base font-semibold text-ink">No public knowledge yet</h3>
            <p class="mt-1.5 max-w-sm text-sm text-ink-muted">
              When someone shares a subject with everyone, it'll appear here for you to add to your
              knowledge.
            </p>
          </div>
        </section>
      </div>
    </section>
  </div>
</template>
