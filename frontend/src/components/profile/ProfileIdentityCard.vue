<script setup lang="ts">
/**
 * ProfileIdentityCard — the "who am I" header of the authed Home (plan 04 §2a).
 *
 *   [ avatar ]  Good morning, Pipo                 [ Profile settings ]
 *               Friday, July 31                    [ View public profile ]
 *               Pipo Jordanoski · @pipoj           [ New space ]
 *               bio, clamped to two lines
 *               github.com/pipoj
 *
 * The greeting comes from `useGreeting()` (browser-local, self-updating) so a
 * tab left open overnight doesn't still say "Good morning" at 9pm.
 *
 * Fully controlled: the parent owns the user and the "new space" flow, so this
 * component stays a pure presentation unit and the page keeps one source of
 * truth for refreshing the space list after a create.
 *
 * `user: null` while authenticated means the session request hasn't landed (or
 * failed) — we render a skeleton rather than crash on `user.username`.
 */
import { computed } from 'vue'
import type { User } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import UserAvatar from '@/components/ui/UserAvatar.vue'
import { useGreeting } from '@/composables/useGreeting'

const props = defineProps<{ user: User | null }>()

const emit = defineEmits<{ 'new-space': [] }>()

const { greeting, todayLabel } = useGreeting()

/** First name only — "Good morning, Pipo" reads better than the full name. */
const firstName = computed(() => {
  const full = props.user?.full_name?.trim()
  if (full) return full.split(/\s+/)[0]
  return props.user?.username ?? ''
})

const greetingLine = computed(() =>
  firstName.value ? `${greeting.value}, ${firstName.value}` : greeting.value,
)

/** "Full Name · @handle", collapsing gracefully when either half is missing. */
const fullName = computed(() => props.user?.full_name?.trim() ?? '')
const handle = computed(() => props.user?.username ?? '')

/** github.com/handle — the stored value is already a normalised profile URL. */
const githubLabel = computed(() =>
  (props.user?.github_url ?? '').replace(/^https?:\/\//, '').replace(/\/$/, ''),
)
</script>

<template>
  <!-- Loading / unreachable session: skeleton, never a crash. -->
  <section v-if="!user" class="card p-6" aria-busy="true">
    <div class="flex items-start gap-5">
      <div class="skeleton h-20 w-20 shrink-0 rounded-full" />
      <div class="min-w-0 flex-1 space-y-2.5 pt-1">
        <div class="skeleton h-7 w-64 max-w-full rounded-lg" />
        <div class="skeleton h-4 w-40 max-w-full rounded-lg" />
        <div class="skeleton h-4 w-52 max-w-full rounded-lg" />
      </div>
    </div>
  </section>

  <section v-else class="card p-6">
    <div class="flex flex-col gap-5 sm:flex-row sm:items-start sm:justify-between">
      <!-- Identity -->
      <div class="flex min-w-0 items-start gap-4 sm:gap-5">
        <!-- UserAvatar tops out at h-14; the profile header wants 80px, so the
             size class is overridden here rather than adding a fourth size to
             the shared primitive for a single caller. -->
        <UserAvatar :user="user" size="lg" class="!h-20 !w-20 !text-2xl" />

        <div class="min-w-0">
          <h1 class="font-display text-2xl font-bold tracking-tight text-ink sm:text-3xl">
            {{ greetingLine }}
          </h1>
          <p class="mt-1 text-sm text-ink-muted">{{ todayLabel }}</p>

          <p class="mt-2.5 flex flex-wrap items-center gap-x-2 text-sm text-ink-soft">
            <span v-if="fullName" class="font-medium text-ink">{{ fullName }}</span>
            <span v-if="fullName && handle" aria-hidden="true" class="text-ink-faint">·</span>
            <span v-if="handle" class="text-ink-muted">@{{ handle }}</span>
            <RouterLink
              v-else
              :to="{ name: 'settings' }"
              class="text-accent-ink underline-offset-2 hover:underline"
            >
              Pick a username
            </RouterLink>
          </p>

          <p v-if="user.bio" class="mt-2 line-clamp-2 max-w-prose text-sm text-ink-muted">
            {{ user.bio }}
          </p>

          <a
            v-if="user.github_url"
            :href="user.github_url"
            target="_blank"
            rel="noopener noreferrer"
            class="mt-2 inline-flex items-center gap-1.5 text-xs text-ink-muted transition-colors hover:text-accent-ink"
          >
            <AppIcon name="external" class="h-3.5 w-3.5" />
            {{ githubLabel }}
          </a>
        </div>
      </div>

      <!-- Actions. Wrap instead of a fixed column so they stack cleanly on
           mobile without a second breakpoint-specific layout. -->
      <div class="flex flex-wrap items-center gap-2 sm:justify-end">
        <RouterLink :to="{ name: 'settings' }" class="btn-outline px-3.5 py-2 text-sm">
          <AppIcon name="settings" class="h-4 w-4" />
          Profile settings
        </RouterLink>

        <!-- "View as public" (v5, report #2/#6) — one phrase across all three
             doors into /u/:me (here, UserMenu, Settings) so it consistently
             reads as a preview rather than as "my profile". Destination is
             unchanged. Short enough now that mobile needs no second label. -->
        <RouterLink
          v-if="handle"
          :to="{ name: 'user-profile', params: { username: handle } }"
          class="btn-ghost px-3.5 py-2 text-sm"
        >
          <AppIcon name="globe" class="h-4 w-4" />
          View as public
        </RouterLink>

        <button
          type="button"
          class="btn-primary px-3.5 py-2 text-sm"
          @click="emit('new-space')"
        >
          <AppIcon name="plus" class="h-4 w-4" />
          New space
        </button>
      </div>
    </div>
  </section>
</template>
