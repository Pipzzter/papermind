<script setup lang="ts">
/**
 * AppHeader v2 (Paper & Ink — CONTRACTS C6 / DESIGN §8.6).
 *
 * Sticky header: BrandMark (-> /) on the left, the center-left nav links
 * (Home · Library · Chat · Study — Home always, the rest authed-gated), then the
 * ThemeToggle and UserMenu on the right. Active links get a 2px accent underline.
 *
 * `compact` (Session 5 mounts it in chat): shrinks the height 64 -> 52px, runs
 * full-width, collapses the center links behind a "☰" popover under 1024px, and
 * renders the `#context` slot (e.g. the chat space breadcrumb) beside the brand.
 * Non-compact rendering on existing pages is otherwise unchanged.
 */
import { ref, onBeforeUnmount } from 'vue'
import { useAuthStore } from '@/stores/auth'
import BrandMark from '@/components/ui/BrandMark.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import ThemeToggle from '@/components/ui/ThemeToggle.vue'
import UserMenu from '@/components/layout/UserMenu.vue'

withDefaults(defineProps<{ compact?: boolean }>(), { compact: false })

const auth = useAuthStore()

type NavLink = { to: string; label: string; icon: 'home' | 'layers' | 'chat' | 'graduation'; exact?: boolean; always?: boolean }
const NAV_LINKS: NavLink[] = [
  { to: '/', label: 'Home', icon: 'home', exact: true, always: true },
  { to: '/library', label: 'Library', icon: 'layers' },
  { to: '/chat', label: 'Chat', icon: 'chat' },
  { to: '/study', label: 'Study', icon: 'graduation' },
]
/** Utilities applied to an active link (ink text + revealed underline). */
const ACTIVE = 'text-ink after:opacity-100'

// Compact-mode "☰" popover (only used under lg when compact).
const menuOpen = ref(false)
function closeMenu() {
  menuOpen.value = false
}
function toggleMenu() {
  menuOpen.value = !menuOpen.value
}
function onWindowClick() {
  if (menuOpen.value) closeMenu()
}
window.addEventListener('click', onWindowClick)
onBeforeUnmount(() => window.removeEventListener('click', onWindowClick))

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
    <div
      class="flex items-center gap-3"
      :class="compact ? 'px-4 py-2.5' : 'mx-auto max-w-7xl px-4 py-3.5 sm:px-6'"
    >
      <!-- Left: brand (+ optional context breadcrumb in compact mode) -->
      <RouterLink
        to="/"
        class="shrink-0 rounded-lg transition-opacity hover:opacity-90 focus-visible:opacity-90"
        aria-label="PaperMind home"
      >
        <BrandMark :size="compact ? 'sm' : 'md'" />
      </RouterLink>

      <div v-if="$slots.context" class="min-w-0 flex-1">
        <slot name="context" />
      </div>

      <!-- Center-left: inline nav links (collapsed under lg when compact) -->
      <nav
        class="items-center gap-1"
        :class="compact ? 'hidden lg:flex' : 'flex'"
      >
        <template v-for="link in NAV_LINKS" :key="link.to">
          <RouterLink
            v-if="link.always || auth.isAuthenticated"
            :to="link.to"
            class="relative inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium text-ink-muted transition-colors hover:text-ink after:pointer-events-none after:absolute after:inset-x-3 after:-bottom-1.5 after:h-0.5 after:rounded-full after:bg-accent after:opacity-0 after:transition-opacity"
            :active-class="link.exact ? undefined : ACTIVE"
            :exact-active-class="link.exact ? ACTIVE : undefined"
          >
            <AppIcon :name="link.icon" class="h-4 w-4" />
            <span :class="compact ? '' : 'hidden sm:inline'">{{ link.label }}</span>
          </RouterLink>
        </template>
      </nav>

      <!-- Right cluster -->
      <div class="ml-auto flex items-center gap-1.5 sm:gap-2">
        <!-- Compact: "☰" popover trigger for the collapsed links -->
        <div v-if="compact" class="relative lg:hidden" @click.stop @keydown.esc="closeMenu">
          <button
            type="button"
            class="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-line bg-surface-soft text-ink-soft transition-colors hover:border-line-strong hover:bg-surface-hover hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
            :aria-expanded="menuOpen"
            aria-haspopup="menu"
            aria-label="Navigation menu"
            @click="toggleMenu"
          >
            <svg viewBox="0 0 24 24" class="h-5 w-5" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" aria-hidden="true">
              <path d="M4 7h16M4 12h16M4 17h16" />
            </svg>
          </button>
          <transition
            enter-active-class="transition duration-150 ease-out"
            enter-from-class="opacity-0 -translate-y-1"
            enter-to-class="opacity-100 translate-y-0"
            leave-active-class="transition duration-100 ease-in"
            leave-from-class="opacity-100 translate-y-0"
            leave-to-class="opacity-0 -translate-y-1"
          >
            <div v-if="menuOpen" class="card absolute right-0 mt-2 w-52 overflow-hidden p-1.5 shadow-elevated" role="menu">
              <template v-for="link in NAV_LINKS" :key="link.to">
                <RouterLink
                  v-if="link.always || auth.isAuthenticated"
                  :to="link.to"
                  class="flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-ink-soft transition-colors hover:bg-surface-soft hover:text-ink"
                  :active-class="link.exact ? undefined : 'bg-surface-soft text-ink'"
                  :exact-active-class="link.exact ? 'bg-surface-soft text-ink' : undefined"
                  role="menuitem"
                  @click="closeMenu"
                >
                  <AppIcon :name="link.icon" class="h-4 w-4 text-ink-muted" />
                  {{ link.label }}
                </RouterLink>
              </template>
            </div>
          </transition>
        </div>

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
          <AppIcon :name="retryingSession ? 'spinner' : 'refresh'" class="h-3.5 w-3.5" :class="retryingSession ? 'animate-spin' : ''" />
          <span class="hidden sm:inline">Reconnect</span>
        </button>

        <!-- User menu (only when authenticated + loaded) -->
        <UserMenu v-else-if="auth.isAuthenticated" />
      </div>
    </div>
  </header>
</template>
