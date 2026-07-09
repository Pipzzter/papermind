<script setup lang="ts">
/**
 * StudyPage — the study area for a subject.
 *
 * Route `/study/:owner?/:subjectSlug?`. Resolves the owner+slug to a subject via
 * the subjects API (falling back to a subject picker when no/unknown slug). Slugs
 * are unique per owner, so resolution matches on BOTH owner and slug. Three tabs
 * — Guides / Quizzes / Flashcards — each a self-contained component reading from
 * the study store. Shows a friendly banner when the user has no Gemini key
 * (generation needs it), matching the chat/upload pattern.
 */
import { ref, onMounted, onUnmounted, watch, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { subjectsApi } from '@/api/services'
import { useAuthStore } from '@/stores/auth'
import { useStudyStore } from '@/stores/study'
import type { Subject } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import GuidesTab from '@/components/study/GuidesTab.vue'
import QuizzesTab from '@/components/study/QuizzesTab.vue'
import FlashcardsTab from '@/components/study/FlashcardsTab.vue'

type Tab = 'guides' | 'quizzes' | 'flashcards'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const study = useStudyStore()

const subjects = ref<Subject[]>([])
const subject = ref<Subject | null>(null)
const loadingSubjects = ref(false)
const subjectsError = ref('')
const activeTab = ref<Tab>('guides')

const tabs: { id: Tab; label: string; icon: 'book-open' | 'quiz' | 'cards' }[] = [
  { id: 'guides', label: 'Guides', icon: 'book-open' },
  { id: 'quizzes', label: 'Quizzes', icon: 'quiz' },
  { id: 'flashcards', label: 'Flashcards', icon: 'cards' },
]

const hasGeminiKey = computed(() => auth.hasGeminiKey)

onMounted(async () => {
  loadingSubjects.value = true
  subjectsError.value = ''
  try {
    // Ensure we know whether the user has a Gemini key (banner).
    if (!auth.user) await auth.fetchMe().catch(() => {})
    const res = await subjectsApi.list()
    subjects.value = res.subjects
    resolveFromSlug()
  } catch {
    subjectsError.value = 'Could not load your spaces.'
  } finally {
    loadingSubjects.value = false
  }
})

function resolveFromSlug() {
  const owner = route.params.owner as string | undefined
  const slug = route.params.subjectSlug as string | undefined
  if (owner && slug) {
    const match = subjects.value.find(
      (s) => s.owner_username === owner && s.slug === slug,
    )
    if (match) {
      selectSubject(match, { updateUrl: false })
      return
    }
  }
  // No slug or unknown owner/slug: default to the first subject if there is
  // exactly one, else leave the picker showing.
  const only = subjects.value.length === 1 ? subjects.value[0] : null
  if (only) {
    selectSubject(only)
  }
}

function selectSubject(s: Subject, opts: { updateUrl?: boolean } = {}) {
  // Stop any generation polling for the space we're leaving before switching.
  study.stopPolling()
  subject.value = s
  if (opts.updateUrl !== false) {
    // Owner-scoped study URL; bare /study when the owner has no handle (rare).
    router.replace(
      s.owner_username
        ? { name: 'study', params: { owner: s.owner_username, subjectSlug: s.slug } }
        : { name: 'study' },
    )
  }
  study.loadAll(s.id).catch(() => {})
}

// Cancel all generation polling when the study view is torn down, so timers
// don't keep fetching + mutating the store after the user navigates away.
onUnmounted(() => study.stopPolling())

// Re-resolve if the owner/slug changes via navigation.
watch(
  () => [route.params.owner, route.params.subjectSlug],
  () => {
    if (subjects.value.length) resolveFromSlug()
  },
)
</script>

<template>
  <div>
    <!-- Header -->
    <div class="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <p class="eyebrow"><AppIcon name="graduation" class="h-4 w-4" /> Study</p>
        <h1 class="mt-1 text-2xl font-semibold text-ink sm:text-3xl">
          {{ subject ? subject.name : 'Study tools' }}
        </h1>
        <p class="mt-1 text-sm text-ink-muted">
          Guides, quizzes, and flashcards generated from your material.
        </p>
      </div>

      <!-- Subject switcher -->
      <div v-if="subjects.length > 1 || subject" class="min-w-52">
        <label class="mb-1 block text-xs font-medium text-ink-muted">Space</label>
        <select
          :value="subject?.id ?? ''"
          class="w-full rounded-xl border border-line bg-surface-soft px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
          @change="
            (e) => {
              const id = Number((e.target as HTMLSelectElement).value)
              const s = subjects.find((x) => x.id === id)
              if (s) selectSubject(s)
            }
          "
        >
          <option value="" disabled>Choose a space…</option>
          <option v-for="s in subjects" :key="s.id" :value="s.id">{{ s.name }}</option>
        </select>
      </div>
    </div>

    <!-- No-key banner -->
    <div
      v-if="!hasGeminiKey"
      class="mb-6 flex items-start gap-3 rounded-2xl border border-accent/30 bg-accent/10 p-4"
    >
      <AppIcon name="key" class="mt-0.5 h-5 w-5 shrink-0 text-accent-soft" />
      <div class="text-sm">
        <p class="font-medium text-ink">Add your Gemini API key to generate study tools</p>
        <p class="mt-0.5 text-ink-muted">
          Guides, quizzes, and flashcards are generated with your own key.
          <RouterLink to="/profile" class="text-accent-soft underline underline-offset-2">
            Add it in your profile
          </RouterLink>
          .
        </p>
      </div>
    </div>

    <!-- Loading / errors / empty -->
    <div v-if="loadingSubjects" class="flex items-center gap-2 py-16 text-ink-muted">
      <AppIcon name="spinner" class="h-5 w-5 animate-spin" /> Loading…
    </div>
    <p v-else-if="subjectsError" class="py-16 text-center text-danger">{{ subjectsError }}</p>

    <div
      v-else-if="subjects.length === 0"
      class="card grid place-items-center gap-3 px-6 py-20 text-center"
    >
      <AppIcon name="graduation" class="h-10 w-10 text-ink-faint" />
      <div>
        <p class="font-medium text-ink">No spaces yet</p>
        <p class="mt-1 text-sm text-ink-muted">
          Create a space and upload material first, then come back to study.
        </p>
      </div>
      <RouterLink to="/library" class="btn-primary mt-2 px-4 py-2 text-sm">
        <AppIcon name="layers" class="h-4 w-4" /> Go to Library
      </RouterLink>
    </div>

    <!-- Subject chooser prompt (multiple subjects, none picked) -->
    <div
      v-else-if="!subject"
      class="card grid place-items-center gap-3 px-6 py-20 text-center"
    >
      <AppIcon name="compass" class="h-10 w-10 text-ink-faint" />
      <p class="font-medium text-ink">Choose a space to start studying</p>
      <p class="text-sm text-ink-muted">Pick one from the dropdown above.</p>
    </div>

    <!-- Tabs -->
    <template v-else>
      <div class="mb-6 flex gap-1 border-b border-line">
        <button
          v-for="t in tabs"
          :key="t.id"
          type="button"
          class="relative -mb-px inline-flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium transition-colors"
          :class="
            activeTab === t.id
              ? 'border-accent text-ink'
              : 'border-transparent text-ink-muted hover:text-ink'
          "
          @click="activeTab = t.id"
        >
          <AppIcon :name="t.icon" class="h-4 w-4" />
          {{ t.label }}
        </button>
      </div>

      <KeepAlive>
        <GuidesTab v-if="activeTab === 'guides'" :key="`g-${subject.id}`" :subject-id="subject.id" />
        <QuizzesTab v-else-if="activeTab === 'quizzes'" :key="`q-${subject.id}`" :subject-id="subject.id" />
        <FlashcardsTab v-else :key="`f-${subject.id}`" :subject-id="subject.id" />
      </KeepAlive>
    </template>
  </div>
</template>
