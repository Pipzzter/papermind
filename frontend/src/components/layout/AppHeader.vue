<script setup lang="ts">
import { ref } from 'vue'
import { useAuthStore } from '@/stores/auth'
import BrandMark from '@/components/ui/BrandMark.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import UserMenu from '@/components/layout/UserMenu.vue'

const auth = useAuthStore()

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
      </nav>
    </div>
  </header>
</template>
