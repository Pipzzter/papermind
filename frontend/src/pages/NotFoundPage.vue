<script setup lang="ts">
/**
 * Themed 404 page for unknown URLs (previously rendered blank). Kept simple:
 * brand mark, a clear message and a way back home / into the app.
 */
import BrandMark from '@/components/ui/BrandMark.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
</script>

<template>
  <div class="flex min-h-[70vh] items-center justify-center animate-fade-in">
    <section class="mx-auto max-w-md px-4 text-center">
      <div class="flex justify-center">
        <BrandMark size="md" />
      </div>

      <p
        class="mt-8 bg-gradient-to-br from-ink to-accent-ink bg-clip-text text-6xl font-extrabold tracking-tight text-transparent"
      >
        404
      </p>
      <h1 class="mt-3 text-2xl font-bold tracking-tight text-ink">Page not found</h1>
      <p class="mx-auto mt-3 max-w-sm text-sm leading-relaxed text-ink-soft">
        The page you're looking for doesn't exist or may have moved. Let's get you back on track.
      </p>

      <div class="mt-8 flex flex-wrap items-center justify-center gap-3">
        <RouterLink to="/" class="btn-primary px-5 py-2.5 text-sm">
          <AppIcon name="home" class="h-4 w-4" />
          Back home
        </RouterLink>
        <RouterLink to="/chat" class="btn-ghost px-5 py-2.5 text-sm">
          <AppIcon name="chat" class="h-4 w-4" />
          Start chatting
        </RouterLink>
      </div>
    </section>
  </div>
</template>
