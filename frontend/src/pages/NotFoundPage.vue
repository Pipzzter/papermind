<script setup lang="ts">
/**
 * Themed 404 page for unknown URLs (also used for unknown profiles/spaces).
 * On-brand (Paper & Ink): brand mark, a big Playfair "404", a clear message,
 * and two ways back into the app — Home and Discover (PRODUCT §4.14). `/library`
 * is still the right URL; only the label changed in refactor v4.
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

      <p class="pm-warm mt-8 font-display text-7xl font-bold leading-none tracking-tight">404</p>
      <h1 class="mt-4 font-display text-2xl font-bold tracking-tight text-ink">Page not found</h1>
      <p class="mx-auto mt-3 max-w-sm text-sm leading-relaxed text-ink-soft">
        The page you're looking for doesn't exist or may have moved. Let's get you back on track.
      </p>

      <div class="mt-8 flex flex-wrap items-center justify-center gap-3">
        <RouterLink to="/" class="btn-primary px-5 py-2.5 text-sm">
          <AppIcon name="home" class="h-4 w-4" />
          Back home
        </RouterLink>
        <RouterLink to="/library" class="btn-outline px-5 py-2.5 text-sm">
          <AppIcon name="compass" class="h-4 w-4" />
          Discover spaces
        </RouterLink>
      </div>
    </section>
  </div>
</template>

<style scoped>
/* Warm accent "404" (coral clip) — scoped so the §12 sweep stays zero. */
.pm-warm {
  background: linear-gradient(
    120deg,
    var(--color-ink) 0%,
    var(--color-accent-ink) 60%,
    var(--color-accent) 100%
  );
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}
</style>
