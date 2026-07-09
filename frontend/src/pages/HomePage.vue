<script setup lang="ts">
/**
 * HomePage — the dual-mode `/` switcher (DECISIONS D7).
 *
 * Guests see the marketing LandingView; authed users see the interim
 * DashboardPlaceholder. The template is kept deliberately trivial so Session 5
 * only has to swap the AUTHED branch below: replace <DashboardPlaceholder /> with
 * the real <DashboardView /> (guest branch stays LandingView).
 */
import { useAuthStore } from '@/stores/auth'
import LandingView from '@/components/home/LandingView.vue'
import DashboardPlaceholder from '@/components/home/DashboardPlaceholder.vue'

const auth = useAuthStore()
</script>

<template>
  <!-- Session 5: swap DashboardPlaceholder -> DashboardView on this authed branch. -->
  <DashboardPlaceholder v-if="auth.isAuthenticated" />
  <LandingView v-else />
</template>
