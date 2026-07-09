<script setup lang="ts">
/**
 * UserMenu — the top-right account avatar + dropdown (CONTRACTS C7). Extracted
 * from AppHeader so the same menu can be reused in other shells (Session 4's
 * chat header). Shows the UserAvatar primitive as the trigger; the dropdown
 * lists the profile link and log-out.
 *
 * Interaction: opens on click, closes on outside click (window), on Escape
 * (returning focus to the trigger), and after choosing an item. On open, focus
 * moves to the first menu item for keyboard users.
 */
import { ref, computed, nextTick, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import UserAvatar from '@/components/ui/UserAvatar.vue'
import AppIcon from '@/components/ui/AppIcon.vue'

const auth = useAuthStore()
const router = useRouter()

const menuOpen = ref(false)
const buttonRef = ref<HTMLButtonElement | null>(null)
const menuRef = ref<HTMLElement | null>(null)

const userLabel = computed(() => auth.user?.full_name || auth.user?.email || '')

async function openMenu() {
  menuOpen.value = true
  // Move focus into the menu so keyboard users land on the first action.
  await nextTick()
  menuRef.value
    ?.querySelector<HTMLElement>('[role="menuitem"]')
    ?.focus()
}

function closeMenu(returnFocus = false) {
  if (!menuOpen.value) return
  menuOpen.value = false
  if (returnFocus) buttonRef.value?.focus()
}

function toggleMenu() {
  if (menuOpen.value) closeMenu()
  else openMenu()
}

function onWindowClick() {
  // Close on any outside click; the wrapper stops propagation for inside clicks.
  if (menuOpen.value) closeMenu()
}

window.addEventListener('click', onWindowClick)
onBeforeUnmount(() => window.removeEventListener('click', onWindowClick))

function logout() {
  closeMenu()
  auth.logout()
  router.push({ name: 'login' })
}
</script>

<template>
  <div class="relative" @click.stop @keydown.esc.stop="closeMenu(true)">
    <button
      ref="buttonRef"
      type="button"
      class="rounded-full transition hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
      :aria-expanded="menuOpen"
      aria-haspopup="menu"
      aria-label="Account menu"
      @click="toggleMenu"
    >
      <UserAvatar :user="auth.user" size="md" />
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
        ref="menuRef"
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
          v-if="auth.user?.username"
          :to="`/u/${auth.user.username}`"
          class="mt-1 flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-ink-soft transition-colors hover:bg-surface-soft hover:text-ink"
          role="menuitem"
          @click="closeMenu()"
        >
          <AppIcon name="user" class="h-4 w-4 text-ink-muted" />
          Your profile
        </RouterLink>
        <RouterLink
          to="/profile"
          class="mt-1 flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-ink-soft transition-colors hover:bg-surface-soft hover:text-ink"
          role="menuitem"
          @click="closeMenu()"
        >
          <AppIcon name="settings" class="h-4 w-4 text-ink-muted" />
          Account &amp; settings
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
</template>
