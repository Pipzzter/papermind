<script setup lang="ts">
/**
 * LandingView — the guest marketing surface at `/` (PRODUCT §4.1, DESIGN §8.7).
 *
 * Rendered by HomePage for logged-out visitors (authed users get the dashboard).
 * Purpose: convert a visitor and look fundable. Pure presentation — no API calls,
 * no fake metrics, no raster assets (the product glimpse is CSS/SVG only). Fully
 * responsive and dual-theme via semantic tokens.
 *
 * Sections: hero (tagline + subline + CTAs + a stylized cited-chat glimpse) ->
 * the four brand value pillars (§8.7 icon tiles) -> a 3-step "how it works" row
 * -> a simple footer. It renders inside DefaultLayout (AppHeader on top), so the
 * theme toggle and Home link live in the shared header.
 */
import BrandMark from '@/components/ui/BrandMark.vue'
import AppIcon from '@/components/ui/AppIcon.vue'

type Tone = 'green' | 'amber' | 'coral'
const TILE: Record<Tone, string> = {
  green: 'bg-success/12 text-success',
  amber: 'bg-amber/15 text-warn',
  coral: 'bg-accent/12 text-accent-ink',
}

// The four value pillars — copy verbatim from the brand boards (PRODUCT §1).
const pillars: {
  title: string
  copy: string
  icon: 'users' | 'chat' | 'target' | 'sparkles'
  tone: Tone
}[] = [
  {
    title: 'Learn Together',
    copy: 'Collaborate and grow with your peers.',
    icon: 'users',
    tone: 'green',
  },
  {
    title: 'Share Knowledge',
    copy: 'Exchange ideas and help each other.',
    icon: 'chat',
    tone: 'coral',
  },
  {
    title: 'Stay Focused',
    copy: 'Tools that keep your learning on track.',
    icon: 'target',
    tone: 'amber',
  },
  {
    title: 'Achieve More',
    copy: 'Together, there are no limits.',
    icon: 'sparkles',
    tone: 'green',
  },
]

const steps: { title: string; copy: string; icon: 'layers' | 'users' | 'graduation' }[] = [
  {
    title: 'Create a space',
    copy: 'Start a shared Knowledge Space for a course or topic and upload your materials.',
    icon: 'layers',
  },
  {
    title: 'Invite your friends',
    copy: 'Share one link — friends join as members in seconds, nothing to set up.',
    icon: 'users',
  },
  {
    title: 'Chat & study together',
    copy: 'Ask cited questions and generate guides, quizzes, and flashcards as a group.',
    icon: 'graduation',
  },
]

const year = new Date().getFullYear()
</script>

<template>
  <div class="animate-fade-in">
    <!-- ============================== HERO ============================== -->
    <section class="grid items-center gap-12 lg:grid-cols-2 lg:gap-10">
      <!-- Left: copy + CTAs -->
      <div class="animate-fade-up text-center lg:text-left">
        <span class="eyebrow justify-center lg:justify-start">
          <span class="h-1.5 w-1.5 rounded-full bg-accent" />
          Collaborative learning platform
        </span>

        <div class="mt-6 flex justify-center lg:justify-start">
          <BrandMark size="lg" />
        </div>

        <h1
          class="mt-6 font-display text-4xl font-bold leading-[1.08] tracking-tight text-ink sm:text-5xl"
        >
          The greatest platform for students
          <span class="pm-warm">learning together</span>.
        </h1>

        <p class="mx-auto mt-6 max-w-xl text-lg leading-relaxed text-ink-soft lg:mx-0">
          Upload your materials into shared Knowledge Spaces, chat with them through AI that cites
          every answer, and study together with guides, quizzes, and flashcards.
        </p>

        <div class="mt-9 flex flex-wrap items-center justify-center gap-3 lg:justify-start">
          <RouterLink to="/register" class="btn-primary px-6 py-3 text-base">
            Get started — it's free
            <AppIcon name="arrow-right" class="h-5 w-5" />
          </RouterLink>
          <RouterLink to="/login" class="btn-outline px-6 py-3 text-base">
            <AppIcon name="user" class="h-5 w-5" />
            Sign in
          </RouterLink>
        </div>

        <p class="mt-4 text-sm text-ink-muted">
          Free to start — sign in with Google or email. Bring your own AI key.
        </p>
      </div>

      <!-- Right: CSS/SVG product glimpse (cited chat + study-group chip) -->
      <div
        class="animate-fade-up relative mx-auto w-full max-w-md lg:max-w-none"
        aria-hidden="true"
      >
        <div class="card overflow-hidden p-4 shadow-elevated sm:p-5">
          <!-- Mock space breadcrumb -->
          <div class="flex items-center gap-2 border-b border-line-soft pb-3">
            <span class="grid h-7 w-7 place-items-center rounded-lg bg-accent/12 text-accent-ink">
              <AppIcon name="book" class="h-4 w-4" />
            </span>
            <span class="font-display text-sm font-semibold text-ink">Linear Algebra</span>
            <span
              class="ml-auto inline-flex items-center gap-1 rounded-full border border-success/30 bg-success/10 px-2 py-0.5 text-[0.68rem] font-medium text-success"
            >
              <AppIcon name="globe" class="h-3 w-3" /> Shared
            </span>
          </div>

          <!-- Conversation -->
          <div class="space-y-3 pt-4">
            <!-- User question (right) -->
            <div class="flex justify-end">
              <p
                class="max-w-[85%] rounded-2xl rounded-br-md bg-accent px-3.5 py-2 text-sm text-on-accent"
              >
                How does the rank–nullity theorem work?
              </p>
            </div>

            <!-- Assistant answer (left) with a citation chip -->
            <div class="flex items-end gap-2">
              <span
                class="pm-spark grid h-7 w-7 shrink-0 place-items-center rounded-full text-on-accent"
              >
                <svg
                  viewBox="0 0 24 24"
                  class="h-4 w-4"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.75"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                >
                  <path d="M12 3.5 13.6 9 19 10.6 13.6 12.2 12 17.7 10.4 12.2 5 10.6 10.4 9z" />
                </svg>
              </span>
              <p
                class="max-w-[85%] rounded-2xl rounded-bl-md border border-line bg-surface-soft px-3.5 py-2 text-sm text-ink-soft"
              >
                For any linear map, rank + nullity equals the dimension of the domain
                <span class="pm-cite">1</span>
              </p>
            </div>
          </div>

          <!-- Mock composer -->
          <div
            class="mt-4 flex items-center gap-2 rounded-xl2 border border-line bg-surface px-3 py-2"
          >
            <span class="text-sm text-ink-faint">Ask about your materials…</span>
            <span
              class="ml-auto grid h-7 w-7 place-items-center rounded-lg bg-accent text-on-accent"
            >
              <AppIcon name="send" class="h-4 w-4" />
            </span>
          </div>
        </div>

        <!-- Floating "Study Group" chip (echoes the brand boards) -->
        <div
          class="card absolute -bottom-5 -left-3 flex items-center gap-2.5 px-3 py-2 shadow-elevated sm:-left-6"
        >
          <span class="grid h-9 w-9 place-items-center rounded-xl bg-success/15 text-success">
            <AppIcon name="users" class="h-5 w-5" />
          </span>
          <div>
            <p class="text-sm font-semibold leading-tight text-ink">Study Group</p>
            <p class="flex items-center gap-1.5 text-xs text-ink-muted">
              <span class="h-1.5 w-1.5 rounded-full bg-success" />
              4 members
            </p>
          </div>
        </div>
      </div>
    </section>

    <!-- ========================== VALUE PILLARS ========================== -->
    <section class="mt-24 sm:mt-28">
      <div class="mx-auto max-w-2xl text-center">
        <span class="eyebrow justify-center">Why papermind</span>
        <h2 class="mt-3 font-display text-3xl font-bold tracking-tight text-ink sm:text-4xl">
          Built for students who learn together
        </h2>
      </div>

      <div class="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
        <div
          v-for="p in pillars"
          :key="p.title"
          class="card flex flex-col items-start p-6 transition duration-150 motion-reduce:transition-none hover:-translate-y-0.5 hover:border-line-strong hover:shadow-elevated motion-reduce:hover:translate-y-0"
        >
          <span class="grid h-12 w-12 place-items-center rounded-xl2" :class="TILE[p.tone]">
            <AppIcon :name="p.icon" class="h-6 w-6" />
          </span>
          <h3 class="mt-5 font-display text-lg font-semibold text-ink">{{ p.title }}</h3>
          <p class="mt-1.5 text-sm leading-relaxed text-ink-muted">{{ p.copy }}</p>
        </div>
      </div>
    </section>

    <!-- ========================== HOW IT WORKS ========================== -->
    <section class="mt-24 sm:mt-28">
      <div class="mx-auto max-w-2xl text-center">
        <span class="eyebrow justify-center">How it works</span>
        <h2 class="mt-3 font-display text-3xl font-bold tracking-tight text-ink sm:text-4xl">
          From zero to studying together in minutes
        </h2>
      </div>

      <ol class="mt-12 grid gap-5 md:grid-cols-3">
        <li v-for="(s, i) in steps" :key="s.title" class="card relative flex flex-col p-6">
          <div class="flex items-center gap-3">
            <span
              class="grid h-9 w-9 shrink-0 place-items-center rounded-full border border-accent/30 bg-accent/10 font-display text-base font-bold text-accent-ink"
            >
              {{ i + 1 }}
            </span>
            <AppIcon :name="s.icon" class="h-5 w-5 text-ink-muted" />
          </div>
          <h3 class="mt-4 font-display text-lg font-semibold text-ink">{{ s.title }}</h3>
          <p class="mt-1.5 text-sm leading-relaxed text-ink-muted">{{ s.copy }}</p>
        </li>
      </ol>

      <div class="mt-12 flex justify-center">
        <RouterLink to="/register" class="btn-primary px-6 py-3 text-base">
          Create your first space
          <AppIcon name="arrow-right" class="h-5 w-5" />
        </RouterLink>
      </div>
    </section>

    <!-- ============================= FOOTER ============================= -->
    <footer class="mt-24 border-t border-line-soft pt-8 sm:mt-28">
      <div class="flex flex-col items-center justify-between gap-6 sm:flex-row">
        <div class="text-center sm:text-left">
          <BrandMark size="sm" />
          <p class="mt-2 max-w-xs text-sm text-ink-muted">
            The greatest platform for students learning together.
          </p>
        </div>
        <nav class="flex items-center gap-5 text-sm">
          <RouterLink
            to="/login"
            class="font-medium text-ink-soft transition-colors hover:text-accent-ink"
          >
            Sign in
          </RouterLink>
          <RouterLink
            to="/register"
            class="font-medium text-ink-soft transition-colors hover:text-accent-ink"
          >
            Create account
          </RouterLink>
        </nav>
      </div>
      <p class="mt-8 text-center text-xs text-ink-faint sm:text-left">© {{ year }} papermind</p>
    </footer>
  </div>
</template>

<style scoped>
/* Warm accent word in the hero headline (ink -> coral clip) — a scoped helper
   using semantic tokens so the DESIGN §12 sweep stays zero in this file. */
.pm-warm {
  background: linear-gradient(100deg, var(--color-accent-ink) 0%, var(--color-accent) 100%);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}

/* Assistant avatar spark — warm amber -> coral disc using semantic tokens
   (scoped, so the §12 sweep stays zero in owned files). */
.pm-spark {
  background: linear-gradient(120deg, var(--color-amber), var(--color-accent));
}

/* Inline citation chip in the mock answer (mirrors the real .citation-btn). */
.pm-cite {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 1.15rem;
  height: 1.15rem;
  margin-left: 0.15rem;
  padding: 0 0.35rem;
  vertical-align: baseline;
  background-color: var(--pm-accent-tint);
  color: var(--color-accent-ink);
  border: 1px solid var(--pm-accent-tint-strong);
  border-radius: 5px;
  font-size: 0.68rem;
  font-weight: 600;
  font-family: var(--font-mono);
  line-height: 1;
}
</style>
