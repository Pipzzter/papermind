<script setup lang="ts">
/**
 * HomePage — the dual-mode `/` switcher (DECISIONS D7).
 *
 * Guests see the marketing LandingView. Authed users see their PROFILE home
 * (refactor v4, plan 04): avatar + details + greeting, then every space they
 * are in as filterable rows. The old DashboardView (quick-action cards + space
 * cards) is gone; its recent-conversations list lives on in ProfileHomePage.
 */
import { useAuthStore } from '@/stores/auth'
import LandingView from '@/components/home/LandingView.vue'
import ProfileHomePage from '@/pages/ProfileHomePage.vue'

const auth = useAuthStore()
</script>

<template>
  <ProfileHomePage v-if="auth.isAuthenticated" />
  <LandingView v-else />
</template>
