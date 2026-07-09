<script setup lang="ts">
/**
 * UserChip — avatar + name identity chip (CONTRACTS C6 / DESIGN §7).
 *
 * Accepts a UserRef-shaped value (or a loose subset, or null). Renders a compact
 * avatar (image, falling back to the coloured initial) plus the display name
 * (full_name -> @username -> "Unknown") and an optional subtitle. When `link` is
 * not false AND a username is present, the chip is a RouterLink to
 * `/u/:username` (the profile route lands in Wave 1).
 *
 * It renders its own compact avatar rather than delegating to UserAvatar: the
 * chip sizes (16/20/28px) and its full_name→username initial fallback don't fit
 * UserAvatar's 28/36/56px + email-based scale. The C6 prop API is unchanged.
 */
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import type { UserRef } from '@/types'

type ChipUser =
  | UserRef
  | { username?: string | null; full_name?: string | null; avatar_url?: string | null }
  | null

const props = withDefaults(
  defineProps<{
    user: ChipUser
    size?: 'xs' | 'sm' | 'md'
    link?: boolean
    subtitle?: string
  }>(),
  {
    size: 'sm',
    link: true,
    subtitle: undefined,
  },
)

const username = computed(() => props.user?.username ?? null)
const fullName = computed(() => props.user?.full_name ?? null)
const avatarUrl = computed(() => props.user?.avatar_url ?? null)

const displayName = computed(
  () => fullName.value || (username.value ? `@${username.value}` : 'Unknown'),
)

const initial = computed(() => {
  const src = (fullName.value || username.value || '').trim()
  return src ? src.charAt(0).toUpperCase() : '?'
})

// Link only when explicitly allowed AND there is a username to route to.
const isLinked = computed(() => props.link !== false && !!username.value)

const SIZES: Record<
  'xs' | 'sm' | 'md',
  { avatar: string; text: string; sub: string; gap: string }
> = {
  xs: { avatar: 'h-4 w-4 text-[0.6rem]', text: 'text-xs', sub: 'text-[0.6rem]', gap: 'gap-1.5' },
  sm: { avatar: 'h-5 w-5 text-[0.65rem]', text: 'text-[0.8125rem]', sub: 'text-[0.6875rem]', gap: 'gap-2' },
  md: { avatar: 'h-7 w-7 text-xs', text: 'text-sm', sub: 'text-xs', gap: 'gap-2' },
}
const sz = computed(() => SIZES[props.size])

// Degrade a broken image URL to the initial, resetting when the source changes.
const imgFailed = ref(false)
watch(avatarUrl, () => {
  imgFailed.value = false
})
const showImage = computed(() => !!avatarUrl.value && !imgFailed.value)
</script>

<template>
  <component
    :is="isLinked ? RouterLink : 'span'"
    :to="isLinked ? `/u/${username}` : undefined"
    :class="[
      'inline-flex min-w-0 items-center',
      sz.gap,
      isLinked ? 'group rounded-md transition-opacity hover:opacity-90 focus-visible:opacity-90' : '',
    ]"
  >
    <img
      v-if="showImage"
      :src="avatarUrl as string"
      :alt="`${displayName}'s avatar`"
      referrerpolicy="no-referrer"
      class="shrink-0 rounded-full object-cover ring-1 ring-line"
      :class="sz.avatar"
      @error="imgFailed = true"
    />
    <span
      v-else
      class="grid shrink-0 place-items-center rounded-full accent-gradient font-semibold text-[#fff8f0] ring-1 ring-line"
      :class="sz.avatar"
      role="img"
      :aria-label="`${displayName}'s avatar`"
    >
      {{ initial }}
    </span>
    <span class="min-w-0">
      <span
        class="block truncate font-medium text-ink"
        :class="[sz.text, isLinked ? 'group-hover:text-accent-ink' : '']"
      >
        {{ displayName }}
      </span>
      <span v-if="subtitle" class="block truncate text-ink-muted" :class="sz.sub">
        {{ subtitle }}
      </span>
    </span>
  </component>
</template>
