<script setup lang="ts">
/**
 * DashboardView — the authenticated Home at `/` (PRODUCT §4.6, rebuilt in
 * Session 5). Answers "where was I?" as a daily start screen:
 *  - a time-of-day greeting + today's date,
 *  - quick actions (New space / Upload material / Start chatting),
 *  - Recent conversations (top 5, cross-space, → open in chat),
 *  - Your spaces (up to 6 cards → the Space page, reusing LibrarySubjectCard) +
 *    an "All spaces →" link to the Library,
 *  - a friendly onboarding empty state for brand-new users.
 *
 * Data comes from the materials store (subjects) + chat store (conversations) —
 * no new endpoints (D6). Loading shows `.skeleton` blocks; a load failure raises
 * a toast instead of silently showing an empty dashboard.
 *
 * HomePage renders this for signed-in users (guests get LandingView).
 */
import { computed, onMounted, ref } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useMaterialsStore } from '@/stores/materials'
import { useChatStore } from '@/stores/chat'
import { useToast } from '@/composables/useToast'
import { parseTimestamp } from '@/components/chat/conversationGrouping'
import type { ConversationSummary, Subject } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import LibrarySubjectCard from '@/components/home/LibrarySubjectCard.vue'
import NewSubjectModal from '@/components/home/NewSubjectModal.vue'

const auth = useAuthStore()
const materials = useMaterialsStore()
const chat = useChatStore()
const toast = useToast()

const loading = ref(true)
const showNewSubject = ref(false)

// --- Greeting + date ---------------------------------------------------------
const now = new Date()
const partOfDay = computed(() => {
  const h = now.getHours()
  if (h < 12) return 'morning'
  if (h < 18) return 'afternoon'
  return 'evening'
})
const displayName = computed(() => auth.user?.full_name || auth.user?.username || '')
const greeting = computed(() =>
  displayName.value ? `Good ${partOfDay.value}, ${displayName.value}` : `Good ${partOfDay.value}`,
)
const dateLabel = now.toLocaleDateString(undefined, {
  weekday: 'long',
  month: 'long',
  day: 'numeric',
})

// --- Derived data ------------------------------------------------------------
/** subject_id -> Subject, to resolve a conversation's owner-scoped chat URL. */
const subjectsById = computed(() => {
  const map = new Map<number, Subject>()
  for (const s of materials.subjects) map.set(s.id, s)
  return map
})

/** Top 5 conversations (the store list is already newest-activity-first). */
const recentConversations = computed(() => chat.conversations.slice(0, 5))

/** Up to 6 spaces, most recently created first. */
const dashboardSpaces = computed(() =>
  [...materials.subjects]
    .sort((a, b) => parseTimestamp(b.created_at) - parseTimestamp(a.created_at))
    .slice(0, 6),
)

/** Brand-new user: nothing to show yet -> onboarding empty state. */
const isNewUser = computed(
  () => materials.subjects.length === 0 && chat.conversations.length === 0,
)

/**
 * Open a recent conversation in chat. Resolve the owner-scoped URL from the
 * space so ChatPage preselects it; `?c=` deep-links the exact conversation.
 * Falls back to bare /chat when the space's owner has no handle.
 */
function conversationLink(conv: ConversationSummary): string {
  const subject = subjectsById.value.get(conv.subject_id)
  if (subject?.owner_username) {
    return `/chat/${subject.owner_username}/${subject.slug}?c=${conv.id}`
  }
  return '/chat'
}

/** Compact relative time ("just now", "5m ago", "3d ago", …). */
function timeAgo(iso: string): string {
  const t = parseTimestamp(iso)
  if (Number.isNaN(t)) return ''
  const diff = Math.max(0, Date.now() - t)
  const min = Math.floor(diff / 60000)
  if (min < 1) return 'just now'
  if (min < 60) return `${min}m ago`
  const hr = Math.floor(min / 60)
  if (hr < 24) return `${hr}h ago`
  const day = Math.floor(hr / 24)
  if (day < 7) return `${day}d ago`
  const wk = Math.floor(day / 7)
  if (wk < 5) return `${wk}w ago`
  const mo = Math.floor(day / 30)
  if (mo < 12) return `${mo}mo ago`
  return `${Math.floor(day / 365)}y ago`
}

// --- Loading -----------------------------------------------------------------
onMounted(async () => {
  loading.value = true
  const [subjectsRes, convsRes] = await Promise.allSettled([
    materials.loadSubjects(),
    chat.loadAllConversations(),
  ])
  if (subjectsRes.status === 'rejected' || convsRes.status === 'rejected') {
    console.error('Dashboard load failed:', subjectsRes, convsRes)
    toast.error('Could not load your dashboard. Some items may be missing.')
  }
  loading.value = false
})

async function onSubjectCreated() {
  showNewSubject.value = false
  try {
    await materials.loadSubjects()
    toast.success('Space created')
  } catch {
    /* the list will refresh on the next visit; non-fatal */
  }
}
</script>

<template>
  <div class="animate-fade-in">
    <!-- ============================ Greeting ============================ -->
    <header class="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 class="font-display text-3xl font-bold tracking-tight text-ink sm:text-4xl">
          {{ greeting }}
        </h1>
        <p class="mt-1.5 text-sm text-ink-muted">{{ dateLabel }}</p>
      </div>
    </header>

    <!-- ========================== Quick actions ========================= -->
    <section class="mt-8 grid gap-4 sm:grid-cols-3" aria-label="Quick actions">
      <button
        type="button"
        class="card group flex items-center gap-3.5 p-4 text-left transition duration-150 motion-reduce:transition-none hover:-translate-y-0.5 hover:border-line-strong hover:shadow-elevated motion-reduce:hover:translate-y-0"
        @click="showNewSubject = true"
      >
        <span class="grid h-11 w-11 shrink-0 place-items-center rounded-xl2 bg-accent/12 text-accent-ink">
          <AppIcon name="plus" class="h-5 w-5" />
        </span>
        <span class="min-w-0">
          <span class="block font-display text-base font-semibold text-ink">New space</span>
          <span class="block text-sm text-ink-muted">Start a shared Space</span>
        </span>
      </button>

      <RouterLink
        to="/library"
        class="card group flex items-center gap-3.5 p-4 transition duration-150 motion-reduce:transition-none hover:-translate-y-0.5 hover:border-line-strong hover:shadow-elevated motion-reduce:hover:translate-y-0"
      >
        <span class="grid h-11 w-11 shrink-0 place-items-center rounded-xl2 bg-success/12 text-success">
          <AppIcon name="upload" class="h-5 w-5" />
        </span>
        <span class="min-w-0">
          <span class="block font-display text-base font-semibold text-ink">Upload material</span>
          <span class="block text-sm text-ink-muted">Add PDFs to a Space</span>
        </span>
      </RouterLink>

      <RouterLink
        to="/chat"
        class="card group flex items-center gap-3.5 p-4 transition duration-150 motion-reduce:transition-none hover:-translate-y-0.5 hover:border-line-strong hover:shadow-elevated motion-reduce:hover:translate-y-0"
      >
        <span class="grid h-11 w-11 shrink-0 place-items-center rounded-xl2 bg-amber/15 text-warn">
          <AppIcon name="chat" class="h-5 w-5" />
        </span>
        <span class="min-w-0">
          <span class="block font-display text-base font-semibold text-ink">Start chatting</span>
          <span class="block text-sm text-ink-muted">Ask with citations</span>
        </span>
      </RouterLink>
    </section>

    <!-- ============================ Loading ============================= -->
    <div v-if="loading" class="mt-12 space-y-10" aria-hidden="true">
      <div class="space-y-3">
        <div class="skeleton h-5 w-40 rounded-lg" />
        <div class="skeleton h-14 rounded-xl2" />
        <div class="skeleton h-14 rounded-xl2" />
      </div>
      <div class="space-y-3">
        <div class="skeleton h-5 w-40 rounded-lg" />
        <div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <div class="skeleton h-40 rounded-2xl" />
          <div class="skeleton h-40 rounded-2xl" />
          <div class="skeleton h-40 rounded-2xl" />
        </div>
      </div>
    </div>

    <!-- ======================= New-user empty state ===================== -->
    <section
      v-else-if="isNewUser"
      class="mt-12 flex flex-col items-center rounded-2xl border border-line bg-surface/60 px-6 py-14 text-center"
    >
      <span class="grid h-14 w-14 place-items-center rounded-xl2 bg-accent/12 text-accent-ink">
        <AppIcon name="layers" class="h-7 w-7" />
      </span>
      <h2 class="mt-5 font-display text-2xl font-semibold text-ink">Create your first space</h2>
      <p class="mt-2 max-w-md text-sm leading-relaxed text-ink-muted">
        A Space is where your group keeps its materials, chats with them, and studies together.
        Create one to get started — or open an invite link a friend shared with you.
      </p>
      <div class="mt-7 flex flex-wrap items-center justify-center gap-3">
        <button type="button" class="btn-primary px-5 py-2.5 text-sm" @click="showNewSubject = true">
          <AppIcon name="plus" class="h-4 w-4" />
          Create a space
        </button>
        <RouterLink to="/library" class="btn-outline px-5 py-2.5 text-sm">
          <AppIcon name="compass" class="h-4 w-4" />
          Explore the library
        </RouterLink>
      </div>
      <p class="mt-5 text-xs text-ink-faint">
        Have an invite link? Open it to join a friend's Space instantly.
      </p>

      <!-- Value pillars (icon tiles) — echoes the brand boards. -->
      <ul class="mt-10 grid w-full max-w-2xl gap-3 text-left sm:grid-cols-2">
        <li class="flex items-start gap-3 rounded-xl2 border border-line-soft bg-surface-soft/50 p-3.5">
          <span class="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-success/12 text-success">
            <AppIcon name="users" class="h-5 w-5" />
          </span>
          <span class="min-w-0">
            <span class="block text-sm font-semibold text-ink">Learn together</span>
            <span class="block text-xs text-ink-muted">Collaborate and grow with your peers.</span>
          </span>
        </li>
        <li class="flex items-start gap-3 rounded-xl2 border border-line-soft bg-surface-soft/50 p-3.5">
          <span class="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-accent/12 text-accent-ink">
            <AppIcon name="chat" class="h-5 w-5" />
          </span>
          <span class="min-w-0">
            <span class="block text-sm font-semibold text-ink">Share knowledge</span>
            <span class="block text-xs text-ink-muted">Exchange ideas and help each other.</span>
          </span>
        </li>
      </ul>
    </section>

    <!-- ============================= Content ============================ -->
    <template v-else>
      <!-- Recent conversations -->
      <section v-if="recentConversations.length" class="mt-12">
        <div class="flex items-center justify-between gap-3">
          <h2 class="font-display text-lg font-semibold text-ink">Recent conversations</h2>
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
            <RouterLink
              :to="conversationLink(conv)"
              class="card group flex items-center gap-3 p-3.5 transition duration-150 motion-reduce:transition-none hover:-translate-y-0.5 hover:border-line-strong hover:shadow-elevated motion-reduce:hover:translate-y-0"
            >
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
              <span class="shrink-0 text-xs text-ink-faint">{{ timeAgo(conv.updated_at) }}</span>
            </RouterLink>
          </li>
        </ul>
      </section>

      <!-- Your spaces -->
      <section v-if="dashboardSpaces.length" class="mt-12">
        <div class="flex items-center justify-between gap-3">
          <h2 class="font-display text-lg font-semibold text-ink">Your spaces</h2>
          <RouterLink
            to="/library"
            class="inline-flex items-center gap-1 rounded text-sm font-medium text-accent-ink transition-colors hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
          >
            All spaces
            <AppIcon name="arrow-right" class="h-4 w-4" />
          </RouterLink>
        </div>

        <div class="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <LibrarySubjectCard
            v-for="s in dashboardSpaces"
            :key="s.id"
            :subject="s"
            :badge="s.is_global ? 'public' : 'private'"
          />
        </div>
      </section>
    </template>

    <!-- New space modal -->
    <NewSubjectModal
      v-if="showNewSubject"
      @close="showNewSubject = false"
      @created="onSubjectCreated"
    />
  </div>
</template>
