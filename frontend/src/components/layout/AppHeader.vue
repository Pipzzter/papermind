<script setup lang="ts">
import { ref, computed, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import BrandMark from '@/components/ui/BrandMark.vue'
import AppIcon from '@/components/ui/AppIcon.vue'

const auth = useAuthStore()
const router = useRouter()

const menuOpen = ref(false)

const userInitial = computed(() => {
  const u = auth.user
  if (!u) return '?'
  return (u.full_name || u.email).charAt(0).toUpperCase()
})

const userLabel = computed(() => auth.user?.full_name || auth.user?.email || '')

function toggleMenu() {
  menuOpen.value = !menuOpen.value
}

function closeMenu() {
  menuOpen.value = false
}

function onWindowClick() {
  // Close the menu on any outside click; the toggle button stops propagation.
  if (menuOpen.value) closeMenu()
}

function bindOutside() {
  window.addEventListener('click', onWindowClick)
}
function unbindOutside() {
  window.removeEventListener('click', onWindowClick)
}
bindOutside()
onBeforeUnmount(unbindOutside)

function logout() {
  closeMenu()
  auth.logout()
  router.push({ name: 'login' })
}
</script>

<template>
  <header
    class="sticky top-0 z-30 border-b border-line/80 bg-canvas/70 backdrop-blur-xl supports-[backdrop-filter]:bg-canvas/55"
  >
    <div class="mx-auto flex max-w-7xl items-center justify-between px-4 py-3.5 sm:px-6">
      <RouterLink
        to="/"
        class="rounded-lg transition-opacity hover:opacity-90 focus-visible:opacity-90"
        aria-label="PaperMind home"
      >
        <BrandMark />
      </RouterLink>

      <nav class="flex items-center gap-1.5 sm:gap-2">
        <RouterLink
          to="/"
          class="inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm font-medium text-ink-muted transition-colors hover:bg-surface-soft hover:text-ink"
          active-class="text-ink"
        >
          <AppIcon name="home" class="h-4 w-4" />
          <span class="hidden sm:inline">Home</span>
        </RouterLink>
        <RouterLink
          v-if="auth.isAuthenticated"
          to="/library"
          class="inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm font-medium text-ink-muted transition-colors hover:bg-surface-soft hover:text-ink"
          active-class="text-ink"
        >
          <AppIcon name="layers" class="h-4 w-4" />
          <span class="hidden sm:inline">Library</span>
        </RouterLink>
        <RouterLink
          v-if="auth.isAuthenticated"
          to="/study"
          class="inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm font-medium text-ink-muted transition-colors hover:bg-surface-soft hover:text-ink"
          active-class="text-ink"
        >
          <AppIcon name="graduation" class="h-4 w-4" />
          <span class="hidden sm:inline">Study</span>
        </RouterLink>
        <RouterLink to="/chat" class="btn-primary px-4 py-2 text-sm">
          <AppIcon name="chat" class="h-4 w-4" />
          <span>Start chatting</span>
        </RouterLink>

        <!-- User menu (only when authenticated) -->
        <div v-if="auth.isAuthenticated" class="relative" @click.stop>
          <button
            type="button"
            class="grid h-9 w-9 place-items-center rounded-full border border-line bg-surface-soft text-sm font-semibold text-ink-soft transition-colors hover:border-line-strong hover:text-ink"
            :aria-expanded="menuOpen"
            aria-haspopup="menu"
            aria-label="Account menu"
            @click="toggleMenu"
          >
            {{ userInitial }}
          </button>

          <transition
            enter-active-class="transition duration-150 ease-out"
            enter-from-class="opacity-0 -translate-y-1"
            enter-to-class="opacity-100 translate-y-0"
            leave-active-class="transition duration-100 ease-in"
            leave-from-class="opacity-100 translate-y-0"
            leave-to-class="opacity-0 -translate-y-1"
          >
            <div
              v-if="menuOpen"
              class="card absolute right-0 mt-2 w-60 overflow-hidden p-1.5 shadow-elevated"
              role="menu"
            >
              <div class="border-b border-line px-3 py-2.5">
                <div class="truncate text-sm font-medium text-ink">{{ userLabel }}</div>
                <div v-if="auth.user?.full_name" class="truncate text-xs text-ink-muted">
                  {{ auth.user.email }}
                </div>
                <div
                  class="mt-1.5 inline-flex items-center gap-1 text-[0.7rem]"
                  :class="auth.hasGeminiKey ? 'text-success' : 'text-ink-muted'"
                >
                  <AppIcon :name="auth.hasGeminiKey ? 'check' : 'alert'" class="h-3 w-3" />
                  {{ auth.hasGeminiKey ? 'Gemini key set' : 'No Gemini key' }}
                </div>
              </div>

              <RouterLink
                to="/profile"
                class="mt-1 flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-ink-soft transition-colors hover:bg-surface-soft hover:text-ink"
                role="menuitem"
                @click="closeMenu"
              >
                <AppIcon name="settings" class="h-4 w-4 text-ink-muted" />
                Profile &amp; settings
              </RouterLink>
              <button
                type="button"
                class="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-sm text-ink-soft transition-colors hover:bg-danger/10 hover:text-danger"
                role="menuitem"
                @click="logout"
              >
                <AppIcon name="logout" class="h-4 w-4" />
                Log out
              </button>
            </div>
          </transition>
        </div>
      </nav>
    </div>
  </header>
</template>
