<script setup lang="ts">
/**
 * Public profile — `/u/:username` (PRODUCT §4.11, CONTRACTS C3, DECISIONS D4).
 *
 * Shows a user's public identity (avatar, name, @handle, bio, GitHub link,
 * joined date), two honest stats, and their PUBLIC spaces (reusing
 * LibrarySubjectCard). Never shows email or private data. A self-view gets an
 * "Edit profile" button; an unknown handle renders an inline themed 404 card.
 */
import { ref, computed, watch, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { usersApi } from '@/api/services'
import { ApiError } from '@/api/client'
import type { PublicProfile } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import UserAvatar from '@/components/ui/UserAvatar.vue'
import BrandMark from '@/components/ui/BrandMark.vue'
import LibrarySubjectCard from '@/components/home/LibrarySubjectCard.vue'

const route = useRoute()
const auth = useAuthStore()

const profile = ref<PublicProfile | null>(null)
const loading = ref(true)
const notFound = ref(false)
const error = ref('')

const handle = computed(() => String(route.params.username ?? ''))

const isSelf = computed(
  () =>
    !!profile.value &&
    !!auth.user?.username &&
    auth.user.username.toLowerCase() === profile.value.username.toLowerCase(),
)

// The avatar/name-fallback shape UserAvatar expects (no email on this surface).
const avatarUser = computed(() =>
  profile.value
    ? { full_name: profile.value.full_name, email: null, avatar_url: profile.value.avatar_url }
    : null,
)

const displayName = computed(
  () => profile.value?.full_name || (profile.value ? `@${profile.value.username}` : ''),
)

/** GitHub handle for display, parsed back out of the normalized URL. */
const githubHandle = computed(() => {
  const url = profile.value?.github_url
  if (!url) return ''
  return url.replace(/^https?:\/\/(www\.)?github\.com\//i, '').replace(/\/+$/, '')
})

/** "Joined March 2026" (guards an unparseable date). */
const joinedLabel = computed(() => {
  const raw = profile.value?.created_at
  if (!raw) return ''
  const d = new Date(raw)
  if (Number.isNaN(d.getTime())) return ''
  return `Joined ${d.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })}`
})

async function load() {
  loading.value = true
  notFound.value = false
  error.value = ''
  profile.value = null
  try {
    profile.value = await usersApi.getPublicProfile(handle.value)
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) {
      notFound.value = true
    } else {
      error.value = e instanceof Error ? e.message : 'Could not load this profile.'
    }
  } finally {
    loading.value = false
  }
}

onMounted(load)
// Reload when navigating between profiles (/u/a -> /u/b).
watch(handle, load)
</script>

<template>
  <div class="mx-auto max-w-4xl animate-fade-in">
    <!-- Loading skeleton -->
    <div v-if="loading" class="space-y-6">
      <div class="card flex items-center gap-5 p-6">
        <div class="skeleton h-20 w-20 rounded-full" />
        <div class="flex-1 space-y-2.5">
          <div class="skeleton h-6 w-48 rounded" />
          <div class="skeleton h-4 w-32 rounded" />
          <div class="skeleton h-4 w-full max-w-md rounded" />
        </div>
      </div>
      <div class="grid gap-4 sm:grid-cols-2">
        <div class="skeleton h-40 rounded-2xl" />
        <div class="skeleton h-40 rounded-2xl" />
      </div>
    </div>

    <!-- Unknown handle: inline themed 404 -->
    <section
      v-else-if="notFound"
      class="mx-auto mt-6 flex max-w-md flex-col items-center rounded-2xl border border-line bg-surface/60 px-6 py-16 text-center"
    >
      <div class="flex justify-center">
        <BrandMark size="sm" />
      </div>
      <span
        class="mt-8 grid h-12 w-12 place-items-center rounded-2xl border border-line bg-surface-strong text-ink-muted"
      >
        <AppIcon name="user" class="h-6 w-6" />
      </span>
      <h1 class="mt-4 font-display text-2xl font-bold tracking-tight text-ink">
        Profile not found
      </h1>
      <p class="mt-2 max-w-sm text-sm text-ink-muted">
        We couldn't find <span class="font-mono text-ink-soft">@{{ handle }}</span
        >. The handle may be wrong or the account may no longer exist.
      </p>
      <RouterLink to="/library" class="btn-ghost mt-6 px-4 py-2 text-sm">
        <AppIcon name="book" class="h-4 w-4" />
        Browse the library
      </RouterLink>
    </section>

    <!-- Load error (network/5xx) -->
    <section
      v-else-if="error"
      class="mx-auto mt-6 flex max-w-md flex-col items-center rounded-2xl border border-danger/40 bg-danger/10 px-6 py-12 text-center"
    >
      <AppIcon name="alert" class="h-6 w-6 text-danger" />
      <p class="mt-2 text-sm font-medium text-danger">Couldn't load this profile</p>
      <p class="mt-1 max-w-sm text-xs text-ink-muted">{{ error }}</p>
      <button type="button" class="btn-ghost mt-5 px-4 py-2 text-sm" @click="load">
        <AppIcon name="refresh" class="h-4 w-4" />
        Try again
      </button>
    </section>

    <!-- Profile -->
    <template v-else-if="profile">
      <!-- Identity card -->
      <section class="card p-6 sm:p-8">
        <div class="flex flex-col gap-5 sm:flex-row sm:items-start">
          <UserAvatar :user="avatarUser" size="lg" class="!h-20 !w-20 !text-2xl" />
          <div class="min-w-0 flex-1">
            <h1 class="font-display text-2xl font-bold tracking-tight text-ink sm:text-3xl">
              {{ displayName }}
            </h1>
            <p class="mt-0.5 text-sm text-ink-muted">@{{ profile.username }}</p>
            <p v-if="profile.bio" class="mt-3 max-w-2xl whitespace-pre-line text-sm text-ink-soft">
              {{ profile.bio }}
            </p>
            <div class="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
              <a
                v-if="profile.github_url"
                :href="profile.github_url"
                target="_blank"
                rel="noopener noreferrer nofollow"
                class="inline-flex items-center gap-1.5 font-medium text-accent-ink transition-opacity hover:opacity-80"
              >
                <svg viewBox="0 0 16 16" class="h-4 w-4" fill="currentColor" aria-hidden="true">
                  <path
                    d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z"
                  />
                </svg>
                {{ githubHandle }}
              </a>
              <span v-if="joinedLabel" class="inline-flex items-center gap-1.5 text-ink-muted">
                <AppIcon name="clock" class="h-4 w-4" />
                {{ joinedLabel }}
              </span>
            </div>
          </div>
          <RouterLink
            v-if="isSelf"
            to="/profile"
            class="btn-ghost shrink-0 self-start px-3.5 py-2 text-sm"
          >
            <AppIcon name="edit" class="h-4 w-4" />
            Edit profile
          </RouterLink>
        </div>

        <!-- Stats row -->
        <div class="mt-6 grid grid-cols-2 gap-3 border-t border-line pt-5 sm:max-w-md">
          <div class="flex items-center gap-3">
            <span
              class="grid h-10 w-10 place-items-center rounded-xl2 border border-accent/20 bg-accent/10 text-accent-ink"
            >
              <AppIcon name="book" class="h-5 w-5" />
            </span>
            <div>
              <p class="text-lg font-semibold tabular-nums text-ink">
                {{ profile.stats.public_spaces }}
              </p>
              <p class="text-xs text-ink-muted">Public spaces</p>
            </div>
          </div>
          <div class="flex items-center gap-3">
            <span
              class="grid h-10 w-10 place-items-center rounded-xl2 border border-success/20 bg-success/10 text-success"
            >
              <AppIcon name="document" class="h-5 w-5" />
            </span>
            <div>
              <p class="text-lg font-semibold tabular-nums text-ink">
                {{ profile.stats.shared_documents }}
              </p>
              <p class="text-xs text-ink-muted">Shared materials</p>
            </div>
          </div>
        </div>
      </section>

      <!-- Public spaces -->
      <section class="mt-8">
        <h2 class="font-display text-xl font-semibold text-ink">Public spaces</h2>
        <div v-if="profile.spaces.length" class="mt-4 grid gap-4 sm:grid-cols-2">
          <LibrarySubjectCard
            v-for="space in profile.spaces"
            :key="space.id"
            :subject="space"
            badge="public"
          />
        </div>
        <div
          v-else
          class="mt-4 flex flex-col items-center rounded-2xl border border-dashed border-line px-6 py-12 text-center"
        >
          <span
            class="grid h-12 w-12 place-items-center rounded-xl2 border border-line bg-surface-strong text-ink-muted"
          >
            <AppIcon name="globe" class="h-6 w-6" />
          </span>
          <p class="mt-3 text-sm font-medium text-ink">No public spaces yet</p>
          <p class="mt-1 max-w-sm text-sm text-ink-muted">
            {{
              isSelf
                ? 'Publish one of your spaces to show it here.'
                : displayName + ' hasn’t published any spaces yet.'
            }}
          </p>
        </div>
      </section>
    </template>
  </div>
</template>
