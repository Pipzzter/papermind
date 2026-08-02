<script setup lang="ts">
/**
 * MemberStack — compact overlapping avatar stack for a space row (plan 03 §3).
 *
 * Feeds off `Subject.members` (owner first, up to 5 — ORCHESTRATOR C3) and the
 * space's `member_count` as `total`, so a row can show who is in a space without
 * an extra request. Purely decorative: the stack carries ONE aria-label
 * ("{total} members") and every disc inside is aria-hidden, so a screen reader
 * hears a single useful phrase instead of five avatar labels.
 *
 * This is now the ONLY avatar stack: the old `components/space/MemberAvatarStack`
 * (28px profile links, required a separate `count`) was retired in v4 when the
 * Space workbench header switched to this one, so a row and the space header
 * render the same discs. Non-interactive by design — it sits inside rows whose
 * primary target is the name link; profile links live in the Overview tab's
 * member list instead.
 */
import { computed, ref } from 'vue'
import type { UserRef } from '@/types'

const props = withDefaults(
  defineProps<{
    /** Preview members, owner first (as the API orders them). */
    members: UserRef[]
    /** Total people with access; defaults to `members.length`. Drives "+N". */
    total?: number
    size?: 'xs' | 'sm'
    /** How many avatars to render before collapsing the rest into "+N". */
    max?: number
  }>(),
  { total: undefined, size: 'sm', max: 4 },
)

const SIZES: Record<'xs' | 'sm', string> = {
  xs: 'h-5 w-5 text-[0.55rem]',
  sm: 'h-6 w-6 text-[0.65rem]',
}
const sizeClass = computed(() => SIZES[props.size])

const shown = computed(() => props.members.slice(0, Math.max(0, props.max)))
/** `total` is authoritative when given (it counts people beyond the preview). */
const total = computed(() =>
  props.total === undefined ? props.members.length : Math.max(0, props.total),
)
const overflow = computed(() => Math.max(0, total.value - shown.value.length))
const label = computed(() => `${total.value} member${total.value === 1 ? '' : 's'}`)

// Degrade a dead avatar URL to the coloured initial, per-user.
const failed = ref<ReadonlySet<number>>(new Set())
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
  <div
    v-if="shown.length || overflow"
    class="flex shrink-0 items-center -space-x-2"
    role="img"
    :aria-label="label"
  >
    <span
      v-for="(m, i) in shown"
      :key="m.id"
      class="relative rounded-full ring-2 ring-surface"
      :style="{ zIndex: shown.length - i }"
      :title="nameOf(m)"
      aria-hidden="true"
    >
      <img
        v-if="m.avatar_url && !failed.has(m.id)"
        :src="m.avatar_url"
        alt=""
        referrerpolicy="no-referrer"
        class="rounded-full object-cover"
        :class="sizeClass"
        @error="markFailed(m.id)"
      />
      <span
        v-else
        class="grid place-items-center rounded-full accent-gradient font-semibold text-on-accent"
        :class="sizeClass"
      >
        {{ initialOf(m) }}
      </span>
    </span>

    <span
      v-if="overflow > 0"
      class="relative grid place-items-center rounded-full bg-surface-strong px-1 font-semibold text-ink-soft ring-2 ring-surface"
      :class="[sizeClass, 'w-auto min-w-6']"
      :title="`${overflow} more`"
      aria-hidden="true"
    >
      +{{ overflow }}
    </span>
  </div>
</template>
