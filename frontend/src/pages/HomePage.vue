<script setup lang="ts">
/**
 * Minimal landing page: brand, tagline, and exactly two primary actions —
 * start chatting or open the knowledge library. Everything else (subjects grid,
 * stats, how-it-works, CTA) lives elsewhere to keep the entry point clean.
 */
import AppIcon from '@/components/ui/AppIcon.vue'
import BrandMark from '@/components/ui/BrandMark.vue'
</script>

<template>
  <div class="flex min-h-[70vh] items-center justify-center animate-fade-in">
    <section class="mx-auto max-w-2xl px-4 text-center">
      <div class="flex justify-center">
        <BrandMark size="md" />
      </div>

      <span class="eyebrow mt-8 justify-center">
        <span class="h-1.5 w-1.5 rounded-full bg-accent shadow-[0_0_10px_var(--color-accent)]" />
        AI knowledge assistant
      </span>

      <h1 class="mt-4 text-4xl font-extrabold leading-[1.08] tracking-tight sm:text-6xl">
        <span class="text-ink">Chat with your</span>
        <br />
        <span class="text-gradient">documents</span>
      </h1>

      <p class="mx-auto mt-6 max-w-xl text-lg leading-relaxed text-ink-soft">
        Ask questions in plain language and get answers grounded in your own PDFs — each one
        cited back to the exact page.
      </p>

      <div class="mt-10 flex flex-wrap items-center justify-center gap-3">
        <RouterLink to="/chat" class="btn-primary px-6 py-3 text-base">
          <AppIcon name="chat" class="h-5 w-5" />
          Start chatting
        </RouterLink>
        <RouterLink to="/library" class="btn-ghost px-6 py-3 text-base">
          <AppIcon name="layers" class="h-5 w-5" />
          Knowledge library
        </RouterLink>
      </div>
    </section>
  </div>
</template>
