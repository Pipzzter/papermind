<script setup lang="ts">
/**
 * MemberAvatarStack — overlapping member avatars for the Space header
 * (DESIGN §7). Renders up to `max` avatars (owner first, as the API orders them)
 * with a −8px overlap + a canvas ring, then a "+N" disc for the remainder. Data
 * comes from `subjectsApi.membersSummary` ({ count, members }). Each avatar links
 * to the member's profile when a handle is present.
 */
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import type { UserRef } from '@/types'

const props = withDefaults(
  defineProps<{
    members: UserRef[]
    /** Total people with access (drives the "+N" overflow disc). */
    count: number
    /** Max avatars to render before collapsing into "+N". */
    max?: number
  }>(),
  { max: 5 },
)

const shown = computed(() => props.members.slice(0, props.max))
/** People beyond the rendered avatars (count is authoritative; guard negatives). */
const overflow = computed(() => Math.max(0, props.count - shown.value.length))

const failed = ref<Set<number>>(new Set())
function markFailed(id: number) {
  const next = new Set(failed.value)
  next.add(id)
  failed.value = next
}
function nameOf(u: UserRef): string {
  return u.full_name || (u.username ? `@${u.username}` : 'Member')
}
function initialOf(u: UserRef): string {
  const src = (u.full_name || u.username || '').trim()
  return src ? src.charAt(0).toUpperCase() : '?'
}
</script>

<template>
  <div class="flex items-center" :aria-label="`${count} member${count === 1 ? '' : 's'}`">
    <component
      :is="m.username ? RouterLink : 'span'"
      v-for="(m, i) in shown"
      :key="m.id"
      :to="m.username ? `/u/${m.username}` : undefined"
      class="relative -ml-2 first:ml-0 rounded-full ring-2 ring-canvas transition-transform hover:z-10 hover:-translate-y-0.5"
      :style="{ zIndex: shown.length - i }"
      :title="nameOf(m)"
    >
      <img
        v-if="m.avatar_url && !failed.has(m.id)"
        :src="m.avatar_url"
        :alt="nameOf(m)"
        referrerpolicy="no-referrer"
        class="h-7 w-7 rounded-full object-cover"
        @error="markFailed(m.id)"
      />
      <span
        v-else
        class="grid h-7 w-7 place-items-center rounded-full accent-gradient text-[0.7rem] font-semibold text-[#fff8f0]"
        role="img"
        :aria-label="nameOf(m)"
      >
        {{ initialOf(m) }}
      </span>
    </component>

    <span
      v-if="overflow > 0"
      class="relative -ml-2 grid h-7 min-w-7 place-items-center rounded-full bg-surface-strong px-1.5 text-[0.7rem] font-semibold text-ink-soft ring-2 ring-canvas"
      :title="`${overflow} more`"
    >
      +{{ overflow }}
    </span>
  </div>
</template>
