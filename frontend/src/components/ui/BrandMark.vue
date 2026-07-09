<script setup lang="ts">
/**
 * BrandMark v2 — the "papermind" wordmark (Paper & Ink, DESIGN §11).
 *
 * Lowercase Playfair Display 700: `paper` + the arch-M gradient glyph (the "m")
 * + `ind`, all in ink except the warm amber->coral glyph. Sizes sm/md/lg keep
 * the previous prop shape so existing usage sites (header, home, chat, auth,
 * 404) keep working. Pragmatic logo per D1 — no raster assets.
 */
withDefaults(defineProps<{ size?: 'sm' | 'md' | 'lg' }>(), { size: 'md' })

const TEXT_SIZE: Record<'sm' | 'md' | 'lg', string> = {
  sm: 'text-base',
  md: 'text-lg',
  lg: 'text-2xl',
}
</script>

<template>
  <span
    class="inline-flex items-baseline font-display font-bold leading-none tracking-tight text-ink"
    :class="TEXT_SIZE[size]"
    role="img"
    aria-label="papermind"
  >
    <span aria-hidden="true">paper</span>
    <!-- Arch-M glyph (the "m"); height in em so it scales with the wordmark. -->
    <svg
      class="mx-[0.012em] w-auto shrink-0"
      style="height: 0.88em"
      viewBox="0 0 72 64"
      aria-hidden="true"
      focusable="false"
    >
      <defs>
        <linearGradient id="pmArc" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stop-color="#F5B645" />
          <stop offset="1" stop-color="#E76F51" />
        </linearGradient>
      </defs>
      <path
        fill="url(#pmArc)"
        d="M10 56 V33 C10 19 19 12 28 12 c5.2 0 8.9 2.5 11 6.5
          C41.1 14.5 44.8 12 50 12 c9 0 12 7 12 21 v23 H50 V33 c0-6-2.2-9-6.5-9 -4.3 0-6.5 3-6.5 9
          v23 H25 V33 c0-6-2.2-9-6.5-9 -4.3 0-6.5 3-6.5 9 v23 Z"
      />
    </svg>
    <span aria-hidden="true">ind</span>
  </span>
</template>
