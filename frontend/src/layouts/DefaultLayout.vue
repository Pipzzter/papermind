<script setup lang="ts">
/**
 * DefaultLayout — the app shell (refactor-v4 · 02-shell-nav-theme).
 *
 * One header for every page, chosen from `meta.shell` instead of sniffing the
 * URL (the old `/chat` special case is gone — chat no longer mounts a header of
 * its own):
 *
 *   'bare'  -> no header, no padding      (auth pages, choose-username)
 *   'full'  -> header + a viewport-height, unpadded main (chat, space)
 *   'page'  -> header + centred max-w-7xl padded main   (everything else)
 *
 * A `meta.public` route with no `meta.shell` is treated as 'bare' so the auth
 * pages keep their own full-screen shells.
 */
import AppHeader from '@/components/layout/AppHeader.vue'
import { useRoute } from 'vue-router'
import { computed } from 'vue'

type Shell = 'bare' | 'full' | 'page'

const route = useRoute()

const shell = computed<Shell>(() => {
  const declared = route.meta.shell
  if (declared === 'bare' || declared === 'full' || declared === 'page') return declared
  return route.meta.public === true ? 'bare' : 'page'
})

const mainClass = computed(() => {
  if (shell.value === 'bare') return ''
  if (shell.value === 'full') return 'h-[calc(100dvh-var(--app-header-h))] overflow-hidden'
  return 'mx-auto max-w-7xl px-4 py-8 sm:px-6 sm:py-10'
})
</script>

<template>
  <div class="min-h-screen text-ink">
    <AppHeader v-if="shell !== 'bare'" />
    <main :class="mainClass">
      <slot />
    </main>
  </div>
</template>
