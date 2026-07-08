<script setup lang="ts">
/**
 * UserAvatar — the shared avatar primitive (CONTRACTS C7 / DECISIONS D4).
 *
 * Renders the user's profile picture (`avatar_url`) as an <img> when present,
 * otherwise the gradient "initial" circle (reusing `userInitial`). If the image
 * fails to load (e.g. an expired Google URL) it falls back to the initial too,
 * so a broken picture never leaves an empty box.
 *
 * No emits — purely presentational. Used in the app header (via UserMenu), the
 * profile page, and (Session 4) chat message rows.
 */
import { ref, computed, watch } from 'vue'
import { userInitial, type HasNameEmail } from '@/utils/userInitial'

type AvatarUser = HasNameEmail & { avatar_url?: string | null }

const props = withDefaults(
  defineProps<{
    user?: AvatarUser | null
    size?: 'sm' | 'md' | 'lg'
  }>(),
  {
    user: null,
    size: 'md',
  },
)

/** Per-size box + type scale. `md` matches the previous header avatar (h-9),
 * `lg` matches the profile page (h-14). */
const SIZE_CLASSES: Record<'sm' | 'md' | 'lg', string> = {
  sm: 'h-7 w-7 text-[0.7rem]',
  md: 'h-9 w-9 text-sm',
  lg: 'h-14 w-14 text-xl',
}

const sizeClass = computed(() => SIZE_CLASSES[props.size])
const initial = computed(() => userInitial(props.user))
const label = computed(
  () => props.user?.full_name || props.user?.email || 'User',
)

// Track image-load failures so a dead avatar_url degrades to the initial.
const imgFailed = ref(false)
const showImage = computed(() => !!props.user?.avatar_url && !imgFailed.value)
// Reset the failure flag whenever the source changes.
watch(
  () => props.user?.avatar_url,
  () => {
    imgFailed.value = false
  },
)
</script>

<template>
  <img
    v-if="showImage"
    :src="user!.avatar_url as string"
    :alt="`${label}'s avatar`"
    referrerpolicy="no-referrer"
    class="shrink-0 rounded-full object-cover ring-1 ring-white/10"
    :class="sizeClass"
    @error="imgFailed = true"
  />
  <span
    v-else
    class="grid shrink-0 place-items-center rounded-full accent-gradient font-semibold text-white ring-1 ring-white/10"
    :class="sizeClass"
    role="img"
    :aria-label="`${label}'s avatar`"
  >
    {{ initial }}
  </span>
</template>
