<script setup lang="ts">
/**
 * DashboardPlaceholder — the interim authed home (PRODUCT §4.6 is REBUILT in
 * Session 5). Until then, HomePage renders this for signed-in users: the app's
 * hero (moved out of the old HomePage) plus quick entry points, so an authed
 * user still has a usable, on-brand home. Session 5 swaps HomePage's authed
 * branch to the real DashboardView — this component then retires.
 */
import BrandMark from '@/components/ui/BrandMark.vue'
import AppIcon from '@/components/ui/AppIcon.vue'

const quickLinks: {
  to: string
  label: string
  hint: string
  icon: 'layers' | 'chat' | 'graduation'
}[] = [
  { to: '/library', label: 'Library', hint: 'Your Knowledge Spaces', icon: 'layers' },
  { to: '/chat', label: 'Chat', hint: 'Ask with citations', icon: 'chat' },
  { to: '/study', label: 'Study', hint: 'Guides, quizzes, cards', icon: 'graduation' },
]
</script>

<template>
  <div class="animate-fade-in">
    <section class="mx-auto max-w-2xl pt-6 text-center sm:pt-10">
      <div class="flex justify-center">
        <BrandMark size="md" />
      </div>

      <span class="eyebrow mt-8 justify-center">
        <span class="h-1.5 w-1.5 rounded-full bg-accent" />
        Collaborative knowledge platform
      </span>

      <h1
        class="mt-4 font-display text-4xl font-bold leading-[1.1] tracking-tight text-ink sm:text-5xl"
      >
        Chat with your
        <span class="pm-warm">shared materials</span>
      </h1>

      <p class="mx-auto mt-6 max-w-xl text-lg leading-relaxed text-ink-soft">
        Open a space to chat with its documents — every answer cited back to the exact page — or
        jump into study tools built from your material.
      </p>

      <div class="mt-10 flex flex-wrap items-center justify-center gap-3">
        <RouterLink to="/chat" class="btn-primary px-6 py-3 text-base">
          <AppIcon name="chat" class="h-5 w-5" />
          Start chatting
        </RouterLink>
        <RouterLink to="/library" class="btn-outline px-6 py-3 text-base">
          <AppIcon name="layers" class="h-5 w-5" />
          Knowledge library
        </RouterLink>
      </div>
    </section>

    <!-- Quick entry points -->
    <section class="mx-auto mt-16 grid max-w-3xl gap-4 sm:grid-cols-3">
      <RouterLink
        v-for="link in quickLinks"
        :key="link.to"
        :to="link.to"
        class="card group flex flex-col p-5 transition duration-150 motion-reduce:transition-none hover:-translate-y-0.5 hover:border-line-strong hover:shadow-elevated motion-reduce:hover:translate-y-0"
      >
        <span class="grid h-11 w-11 place-items-center rounded-xl2 bg-accent/12 text-accent-ink">
          <AppIcon :name="link.icon" class="h-5 w-5" />
        </span>
        <span class="mt-4 flex items-center gap-1.5 font-display text-base font-semibold text-ink">
          {{ link.label }}
          <AppIcon
            name="arrow-right"
            class="h-4 w-4 -translate-x-1 text-accent-ink opacity-0 transition-all group-hover:translate-x-0 group-hover:opacity-100"
          />
        </span>
        <span class="mt-0.5 text-sm text-ink-muted">{{ link.hint }}</span>
      </RouterLink>
    </section>
  </div>
</template>

<style scoped>
/* Warm accent word (ink -> coral clip) — a scoped helper using semantic tokens
   so the DESIGN §12 sweep stays zero in this file. */
.pm-warm {
  background: linear-gradient(100deg, var(--color-accent-ink) 0%, var(--color-accent) 100%);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}
</style>
