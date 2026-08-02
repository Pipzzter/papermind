<script setup lang="ts">
/**
 * The app's single back affordance (v5, CONTRACTS C5).
 *
 * Two modes, and you should prefer the first:
 *
 * - `to` set  -> renders a `<RouterLink>`. Deterministic: the user always lands
 *   on the same page whatever route they arrived from. Use it whenever the
 *   destination is actually known.
 * - `to` absent -> renders a `<button>` that pops history, but ONLY when the app
 *   owns the previous entry. vue-router writes `{ back: <path> }` into
 *   `window.history.state`, so a null/undefined `back` means the previous entry
 *   is either nothing at all (first page load, or a fresh tab) or some other
 *   origin. In that case we `router.replace(fallback)` instead of `router.back()`
 *   — a user who opened `/u/someone` from a shared link must land somewhere
 *   sensible inside the app, not get bounced out of the SPA into whatever page
 *   they came from. That guard is the entire reason this is a component and not
 *   six copies of `@click="router.back()"`.
 *
 * Markup is `btn-ghost` + the shared `arrow-left` glyph. Pass sizing/spacing
 * utilities through `class` as usual (`btn-ghost` carries no padding of its own).
 */
import { useRouter, type RouteLocationRaw } from 'vue-router'
import AppIcon from './AppIcon.vue'

const props = withDefaults(
  defineProps<{
    /** Explicit destination. When set, this renders a RouterLink and history is not touched. */
    to?: RouteLocationRaw
    /** Visible text next to the arrow. Set `showLabel: false` to keep it as the aria-label only. */
    label?: string
    /** Where to go when history has no in-app entry to pop. */
    fallback?: RouteLocationRaw
    /** Render the label as text. When false the button is icon-only but still named for AT. */
    showLabel?: boolean
  }>(),
  {
    to: undefined,
    label: 'Back',
    fallback: () => ({ name: 'home' }),
    showLabel: true,
  },
)

const router = useRouter()

/**
 * Pop one history entry when the app put it there; otherwise replace with the
 * fallback so we never leave the SPA. `replace` (not `push`) keeps the dead-end
 * page out of history, so a second Back press does not bounce right back to it.
 */
function goBack(): void {
  if (window.history.state?.back != null) {
    router.back()
    return
  }
  router.replace(props.fallback)
}
</script>

<template>
  <RouterLink
    v-if="to !== undefined"
    :to="to"
    :aria-label="showLabel ? undefined : label"
    class="btn-ghost px-3 py-1.5 text-sm"
  >
    <AppIcon name="arrow-left" class="h-4 w-4" />
    <span v-if="showLabel">{{ label }}</span>
  </RouterLink>
  <button
    v-else
    type="button"
    :aria-label="showLabel ? undefined : label"
    class="btn-ghost px-3 py-1.5 text-sm"
    @click="goBack"
  >
    <AppIcon name="arrow-left" class="h-4 w-4" />
    <span v-if="showLabel">{{ label }}</span>
  </button>
</template>
