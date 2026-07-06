<script setup lang="ts">
import AppHeader from '@/components/layout/AppHeader.vue'
import { useRoute } from 'vue-router'
import { computed } from 'vue'

const route = useRoute()
// Chat has its own header; auth pages render their own full-screen shell.
const isChatPage = computed(() => route.path.startsWith('/chat'))
const isAuthPage = computed(() => route.meta.public === true)
const isBare = computed(() => isChatPage.value || isAuthPage.value)
</script>

<template>
  <div class="min-h-screen text-ink">
    <AppHeader v-if="!isBare" />
    <main :class="isBare ? '' : 'mx-auto max-w-7xl px-4 py-10 sm:px-6 sm:py-14'">
      <slot />
    </main>
  </div>
</template>
