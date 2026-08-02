<script setup lang="ts">
/**
 * JoinPage — the invitee side of an invite link (`/join/:token`, DECISIONS D3,
 * CONTRACTS C2). An `open` route: it renders for BOTH guests and authed users.
 *
 * On mount it fetches the public preview (space name, owner, member count —
 * never documents) and branches:
 *  - invalid/expired/revoked/exhausted → error card + "ask for a new link".
 *  - guest → Sign in / Create account, carrying ?redirect=/join/:token so the
 *    user round-trips back here after auth (and, for brand-new Google users, the
 *    choose-username gate carries the same ?redirect — Session 0 owns that gate).
 *  - authed + already a member → "already in this space" + Open space.
 *  - authed + not a member → Join space → accept → toast → go to the Space.
 *
 * "Join space" and "Open space" both call the idempotent accept endpoint, whose
 * response carries owner_username + slug to build the owner-scoped Space URL
 * (`/space/:owner/:slug`, D8 — the Space page lands in Wave 2; until then that
 * URL 404s gracefully).
 */
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { RouteLocationRaw } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { invitesApi } from '@/api/services'
import { ApiError } from '@/api/client'
import { useToast } from '@/composables/useToast'
import type { InvitePreview, InviteAcceptResponse } from '@/types'
import BrandMark from '@/components/ui/BrandMark.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import UserChip from '@/components/ui/UserChip.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const toast = useToast()

const token = computed(() => String(route.params.token ?? ''))
/** The path to return to after a guest signs in / picks a username. */
const redirectPath = computed(() => route.fullPath)

const preview = ref<InvitePreview | null>(null)
const loading = ref(true)
/** Set when a load 404s, or the link dies between preview and accept. */
const failed = ref(false)
const accepting = ref(false)

async function loadPreview() {
  loading.value = true
  failed.value = false
  try {
    preview.value = await invitesApi.preview(token.value)
  } catch {
    // Unknown token (404) or any load failure → show the invalid card.
    preview.value = null
    failed.value = true
  } finally {
    loading.value = false
  }
}

onMounted(loadPreview)

/**
 * High-level page state, derived from the preview + auth. Order matters: an
 * authed member is "member" even for an otherwise-dead link (they're already in).
 */
type JoinState = 'loading' | 'invalid' | 'guest' | 'member' | 'joinable'
const state = computed<JoinState>(() => {
  if (loading.value) return 'loading'
  if (failed.value || !preview.value) return 'invalid'
  if (auth.isAuthenticated && preview.value.already_member) return 'member'
  if (!preview.value.valid) return 'invalid'
  if (!auth.isAuthenticated) return 'guest'
  return 'joinable'
})

const spaceName = computed(() => preview.value?.subject_name ?? 'this space')
const ownerName = computed(() => {
  const o = preview.value?.owner
  return o?.full_name || (o?.username ? `@${o.username}` : 'Someone')
})
const memberLabel = computed(() => {
  const n = preview.value?.member_count ?? 0
  return `${n} ${n === 1 ? 'member' : 'members'}`
})

/** Human reason for an invalid link. */
const invalidMessage = computed(() => {
  switch (preview.value?.reason) {
    case 'expired':
      return 'This invite link has expired.'
    case 'revoked':
      return 'This invite link has been revoked.'
    case 'exhausted':
      return 'This invite link has reached its maximum number of uses.'
    default:
      return 'This invite link is not valid.'
  }
})

function spaceTarget(res: InviteAcceptResponse): RouteLocationRaw {
  // Owner-scoped Space URL (D8). When the owner has no handle
  // (owner_username null) we cannot build a `/space/:owner/:slug` URL at all, so
  // fall back to Home — NOT Discover, which queries with `exclude_mine` and so
  // would hide the very space the user just joined, leaving them staring at a
  // list that does not contain it.
  return res.owner_username ? `/space/${res.owner_username}/${res.slug}` : { name: 'home' }
}

/** Join (or, for an existing member, just open) the space. Accept is idempotent. */
async function joinOrOpen() {
  if (accepting.value) return
  accepting.value = true
  try {
    const res = await invitesApi.accept(token.value)
    if (!res.already_member) toast.success(`You've joined ${res.name}`)
    await router.replace(spaceTarget(res))
  } catch (e) {
    if (e instanceof ApiError && (e.status === 410 || e.status === 404)) {
      // The link died between preview and accept — flip to the invalid card.
      failed.value = true
      preview.value = null
      toast.error('This invite link is no longer active.')
    } else {
      toast.error(
        e instanceof Error ? e.message : 'Could not join this space. Please try again.',
      )
    }
  } finally {
    accepting.value = false
  }
}
</script>

<template>
  <div class="flex min-h-screen items-center justify-center px-4 py-12">
    <div class="w-full max-w-md animate-fade-up">
      <div class="mb-8 flex justify-center">
        <RouterLink to="/" aria-label="PaperMind home">
          <BrandMark />
        </RouterLink>
      </div>

      <div class="card p-7 text-center sm:p-8">
        <!-- Loading -->
        <template v-if="state === 'loading'">
          <div class="mx-auto mb-4 h-12 w-12 skeleton rounded-full" />
          <div class="mx-auto mb-2 h-5 w-2/3 skeleton rounded" />
          <div class="mx-auto h-4 w-1/2 skeleton rounded" />
        </template>

        <!-- Invalid / expired / revoked / exhausted -->
        <template v-else-if="state === 'invalid'">
          <div
            class="mx-auto mb-4 grid h-12 w-12 place-items-center rounded-xl2 bg-danger/10 text-danger"
          >
            <AppIcon name="x-circle" class="h-6 w-6" />
          </div>
          <h1 class="font-display text-xl font-semibold text-ink">Invite unavailable</h1>
          <p class="mt-2 text-sm text-ink-muted">{{ invalidMessage }}</p>
          <p class="mt-1 text-sm text-ink-muted">
            Ask the person who invited you for a new link.
          </p>
          <RouterLink to="/" class="btn-outline mt-6 w-full py-2.5 text-sm">
            Go to Home
          </RouterLink>
        </template>

        <!-- Valid states share the invite header -->
        <template v-else>
          <div class="mb-5 flex justify-center">
            <UserChip
              :user="preview!.owner"
              size="md"
              :link="false"
              subtitle="Invited you to join"
            />
          </div>

          <h1 class="font-display text-2xl font-bold tracking-tight text-ink">
            {{ spaceName }}
          </h1>
          <p class="mt-2 text-sm text-ink-soft">
            <strong class="font-semibold text-ink">{{ ownerName }}</strong>
            invited you to join <strong class="font-semibold text-ink">{{ spaceName }}</strong>
          </p>

          <div
            class="mx-auto mt-4 inline-flex items-center gap-1.5 rounded-full border border-line bg-surface-soft px-3 py-1 text-xs text-ink-muted"
          >
            <span class="h-1.5 w-1.5 rounded-full bg-success-soft" aria-hidden="true" />
            {{ memberLabel }}
          </div>

          <!-- Guest: sign in / create account, carrying ?redirect back here. -->
          <template v-if="state === 'guest'">
            <div class="mt-6 space-y-2.5">
              <RouterLink
                :to="{ path: '/login', query: { redirect: redirectPath } }"
                class="btn-primary w-full py-2.5 text-sm"
              >
                Sign in to join
              </RouterLink>
              <RouterLink
                :to="{ path: '/register', query: { redirect: redirectPath } }"
                class="btn-outline w-full py-2.5 text-sm"
              >
                Create account
              </RouterLink>
            </div>
            <p class="mt-4 text-xs text-ink-muted">
              Sign in to join <strong class="font-medium text-ink-soft">{{ spaceName }}</strong>.
            </p>
          </template>

          <!-- Already a member. -->
          <template v-else-if="state === 'member'">
            <p class="mt-5 flex items-center justify-center gap-1.5 text-sm text-success">
              <AppIcon name="check" class="h-4 w-4" />
              You're already in this space
            </p>
            <button
              type="button"
              class="btn-primary mt-4 w-full py-2.5 text-sm"
              :disabled="accepting"
              @click="joinOrOpen"
            >
              <AppIcon v-if="accepting" name="spinner" class="h-4 w-4 animate-spin" />
              <span>Open space</span>
            </button>
          </template>

          <!-- Authed, not yet a member: join. -->
          <template v-else>
            <button
              type="button"
              class="btn-primary mt-6 w-full py-2.5 text-sm"
              :disabled="accepting"
              @click="joinOrOpen"
            >
              <AppIcon v-if="accepting" name="spinner" class="h-4 w-4 animate-spin" />
              <span>{{ accepting ? 'Joining…' : 'Join space' }}</span>
            </button>
            <RouterLink
              to="/"
              class="mt-3 inline-block text-xs font-medium text-ink-muted transition-colors hover:text-ink"
            >
              Not now
            </RouterLink>
          </template>
        </template>
      </div>
    </div>
  </div>
</template>
