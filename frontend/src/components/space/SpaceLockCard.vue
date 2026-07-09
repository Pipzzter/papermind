<script setup lang="ts">
/**
 * SpaceLockCard — the two "can't show the space" states for the Space page
 * (PRODUCT §4.8): a PRIVATE space the caller can't access (resolver 403) and a
 * NOT-FOUND space (resolver 404). One component, two variants, so both share the
 * centered empty-state styling (DESIGN §9: icon tile + Playfair line + Inter
 * sentence + primary action).
 */
import { computed } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'

const props = withDefaults(
  defineProps<{
    variant?: 'private' | 'not-found'
  }>(),
  { variant: 'private' },
)

const isPrivate = computed(() => props.variant === 'private')
</script>

<template>
  <div class="mx-auto flex max-w-md flex-col items-center rounded-xl3 border border-line bg-surface px-6 py-12 text-center shadow-soft">
    <span
      class="grid h-14 w-14 place-items-center rounded-xl2"
      :class="isPrivate ? 'bg-accent/12 text-accent-ink' : 'bg-surface-strong text-ink-soft'"
    >
      <AppIcon :name="isPrivate ? 'lock' : 'compass'" class="h-7 w-7" />
    </span>

    <h1 class="mt-5 font-display text-2xl font-semibold text-ink">
      {{ isPrivate ? 'This space is private' : 'Space not found' }}
    </h1>
    <p class="mt-2 text-sm leading-relaxed text-ink-muted">
      <template v-if="isPrivate">
        Ask the owner for an invite link to join, or head back home.
      </template>
      <template v-else>
        We couldn’t find that space. The link may be wrong, or it may have been removed.
      </template>
    </p>

    <div class="mt-6 flex items-center gap-2.5">
      <RouterLink to="/" class="btn-primary px-4 py-2.5 text-sm">
        <AppIcon name="home" class="h-4 w-4" />
        Go home
      </RouterLink>
      <RouterLink to="/library" class="btn-ghost px-4 py-2.5 text-sm">
        <AppIcon name="layers" class="h-4 w-4" />
        Browse library
      </RouterLink>
    </div>
  </div>
</template>
