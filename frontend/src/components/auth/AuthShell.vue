<script setup lang="ts">
/**
 * Centered card shell for the auth pages (Paper & Ink). Provides the brand mark,
 * a title/subtitle, the form slot, and a footer slot for the cross-link. Auth
 * pages render "bare" (no AppHeader), so the shell hosts its own ThemeToggle in
 * the corner — guests can switch themes here too (DESIGN §13).
 */
import BrandMark from '@/components/ui/BrandMark.vue'
import ThemeToggle from '@/components/ui/ThemeToggle.vue'

defineProps<{
  title: string
  subtitle: string
}>()
</script>

<template>
  <div class="relative flex min-h-screen items-center justify-center px-4 py-12">
    <div class="absolute right-4 top-4 sm:right-6 sm:top-6">
      <ThemeToggle />
    </div>

    <div class="w-full max-w-md animate-fade-up">
      <div class="mb-8 flex justify-center">
        <RouterLink to="/" aria-label="papermind home">
          <BrandMark size="lg" />
        </RouterLink>
      </div>

      <div class="card p-7 sm:p-8">
        <div class="mb-6 text-center">
          <h1 class="font-display text-2xl font-bold tracking-tight text-ink">{{ title }}</h1>
          <p class="mt-1.5 text-sm text-ink-muted">{{ subtitle }}</p>
        </div>

        <slot />
      </div>

      <div class="mt-6 text-center text-sm text-ink-muted">
        <slot name="footer" />
      </div>
    </div>
  </div>
</template>
