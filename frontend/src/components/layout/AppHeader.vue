<script setup lang="ts">
/**
 * AppHeader v4 — the ONE header (refactor-v4 · 02-shell-nav-theme).
 *
 * There is a single variant now: the old `compact` chat bar is the app-wide
 * shell. Full-width, 56px tall (`h-14`, published as `--app-header-h` in
 * main.css), sticky, translucent. It is mounted exactly once by DefaultLayout —
 * pages never mount their own header; they publish a breadcrumb through
 * `useHeaderContext()` (ORCHESTRATOR C2) which the router clears on navigation.
 *
 * Layout: BrandMark -> crumbs · nav (Home · Discover · Chat) · ThemeToggle,
 * session-retry affordance, UserMenu. `Study` is gone from the nav — Learn now
 * lives inside a Space.
 */
import { ref } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useHeaderContext } from '@/composables/useHeaderContext'
import BrandMark from '@/components/ui/BrandMark.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import ThemeToggle from '@/components/ui/ThemeToggle.vue'
import UserMenu from '@/components/layout/UserMenu.vue'

/** The icon-name union AppIcon accepts (it isn't exported, so derive it). */
type AppIconName = InstanceType<typeof AppIcon>['$props']['name']

const auth = useAuthStore()
const { crumbs } = useHeaderContext()

/** Crumb icons arrive as plain strings (C2); narrow them for AppIcon. */
function iconName(icon: string): AppIconName {
  return icon as AppIconName
}

type NavLink = {
  to: string
  label: string
  icon: AppIconName
  exact?: boolean
  always?: boolean
}
const NAV_LINKS: NavLink[] = [
  { to: '/', label: 'Home', icon: 'home', exact: true, always: true },
  { to: '/library', label: 'Discover', icon: 'compass' },
  { to: '/chat', label: 'Chat', icon: 'chat' },
]
/** Utilities applied to an active link (ink text + revealed underline). */
const ACTIVE = 'text-ink after:opacity-100'

// Session unreachable on bootstrap: offer a retry instead of a bogus "?"
const retryingSession = ref(false)
async function retrySession() {
  if (retryingSession.value) return
  retryingSession.value = true
  try {
    await auth.retrySession()
  } finally {
    retryingSession.value = false
  }
}
</script>

<template>
  <header
    class="sticky top-0 z-30 border-b border-line-soft bg-canvas/85 backdrop-blur-xl supports-[backdrop-filter]:bg-canvas/70"
  >
    <div class="flex h-14 items-center gap-2 px-4 sm:gap-3">
      <!-- Left: brand -->
      <RouterLink
        to="/"
        class="shrink-0 rounded-lg transition-opacity hover:opacity-90 focus-visible:opacity-90"
        aria-label="PaperMind home"
      >
        <BrandMark size="sm" />
      </RouterLink>

      <!-- Page-published breadcrumb (useHeaderContext). Truncates hard so the
           header keeps its shape no matter how long a space name is. -->
      <nav
        v-if="crumbs.length"
        class="flex min-w-0 max-w-[45vw] items-center gap-1 text-sm text-ink-muted"
        aria-label="Breadcrumb"
      >
        <template v-for="(crumb, i) in crumbs" :key="`${i}-${crumb.label}`">
          <AppIcon name="chevron-right" class="h-3.5 w-3.5 shrink-0 text-ink-faint" />
          <RouterLink
            v-if="crumb.to"
            :to="crumb.to"
            class="inline-flex min-w-0 items-center gap-1.5 rounded-lg px-1 py-0.5 transition-colors hover:text-ink"
            :class="i === crumbs.length - 1 ? 'font-medium text-ink' : ''"
            :title="crumb.label"
          >
            <AppIcon
              v-if="crumb.icon"
              :name="iconName(crumb.icon)"
              class="h-4 w-4 shrink-0 text-ink-muted"
            />
            <span class="truncate">{{ crumb.label }}</span>
          </RouterLink>
          <span
            v-else
            class="inline-flex min-w-0 items-center gap-1.5 px-1 py-0.5"
            :class="i === crumbs.length - 1 ? 'font-medium text-ink' : ''"
            :title="crumb.label"
          >
            <AppIcon
              v-if="crumb.icon"
              :name="iconName(crumb.icon)"
              class="h-4 w-4 shrink-0 text-ink-muted"
            />
            <span class="truncate">{{ crumb.label }}</span>
          </span>
        </template>
      </nav>

      <!-- Centre-left nav: labels from md up, icon-only below -->
      <nav class="flex shrink-0 items-center gap-0.5 sm:gap-1" aria-label="Main">
        <template v-for="link in NAV_LINKS" :key="link.to">
          <RouterLink
            v-if="link.always || auth.isAuthenticated"
            :to="link.to"
            class="relative inline-flex items-center gap-1.5 rounded-lg px-2.5 py-2 text-sm font-medium text-ink-muted transition-colors hover:text-ink md:px-3 after:pointer-events-none after:absolute after:inset-x-2.5 after:bottom-0.5 after:h-0.5 after:rounded-full after:bg-accent after:opacity-0 after:transition-opacity md:after:inset-x-3"
            :active-class="link.exact ? undefined : ACTIVE"
            :exact-active-class="link.exact ? ACTIVE : undefined"
            :title="link.label"
          >
            <AppIcon :name="link.icon" class="h-4 w-4" />
            <span class="hidden md:inline">{{ link.label }}</span>
          </RouterLink>
        </template>
      </nav>

      <!-- Right cluster -->
      <div class="ml-auto flex shrink-0 items-center gap-1.5 sm:gap-2">
        <ThemeToggle />

        <!-- Session unreachable on bootstrap: offer a retry instead of a bogus "?" -->
        <button
          v-if="auth.isAuthenticated && !auth.user && auth.sessionUnreachable"
          type="button"
          class="inline-flex items-center gap-1.5 rounded-xl border border-warn/40 bg-warn/10 px-3 py-2 text-xs font-medium text-warn transition-colors hover:bg-warn/20 disabled:opacity-60"
          :disabled="retryingSession"
          title="Couldn't reach the server — retry loading your account"
          @click="retrySession"
        >
          <AppIcon
            :name="retryingSession ? 'spinner' : 'refresh'"
            class="h-3.5 w-3.5"
            :class="retryingSession ? 'animate-spin' : ''"
          />
          <span class="hidden sm:inline">Reconnect</span>
        </button>

        <!-- User menu (only when authenticated + loaded) -->
        <UserMenu v-else-if="auth.isAuthenticated" />
      </div>
    </div>
  </header>
</template>
