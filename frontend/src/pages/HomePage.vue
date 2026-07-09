<script setup lang="ts">
/**
 * HomePage — the dual-mode `/` switcher (DECISIONS D7).
 *
 * Guests see the marketing LandingView; authed users see the Home dashboard.
 * Session 5 swapped the authed branch from the interim DashboardPlaceholder
 * (now retired) to the real DashboardView; the guest branch stays LandingView.
 */
import { useAuthStore } from '@/stores/auth'
import LandingView from '@/components/home/LandingView.vue'
import DashboardView from '@/pages/DashboardView.vue'

const auth = useAuthStore()
</script>

<template>
  <DashboardView v-if="auth.isAuthenticated" />
  <LandingView v-else />
</template>
