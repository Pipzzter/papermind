<script setup lang="ts">
/**
 * Centered card shell for the login / register pages. Provides the brand mark,
 * a title/subtitle, the form slot, and a footer slot for the cross-link.
 */
import BrandMark from '@/components/ui/BrandMark.vue'

defineProps<{
  title: string
  subtitle: string
}>()
</script>

<template>
  <div class="flex min-h-screen items-center justify-center px-4 py-12">
    <div class="w-full max-w-md animate-fade-up">
      <div class="mb-8 flex justify-center">
        <RouterLink to="/" aria-label="PaperMind home">
          <BrandMark />
        </RouterLink>
      </div>

      <div class="card p-7 sm:p-8">
        <div class="mb-6 text-center">
          <h1 class="text-2xl font-bold tracking-tight text-ink">{{ title }}</h1>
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
