<script setup lang="ts">
/** A small status chip for a study artifact's generation status. */
import { computed } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import type { StudyStatus } from '@/types'

const props = defineProps<{ status: StudyStatus }>()

const label = computed(
  () =>
    ({
      pending: 'Queued',
      generating: 'Generating…',
      completed: 'Ready',
      failed: 'Failed',
    })[props.status],
)

const tone = computed(
  () =>
    ({
      pending: 'text-ink-muted border-line bg-surface-soft',
      generating: 'text-accent-soft border-accent/30 bg-accent/10',
      completed: 'text-success border-success/30 bg-success/10',
      failed: 'text-danger border-danger/30 bg-danger/10',
    })[props.status],
)

const isBusy = computed(
  () => props.status === 'pending' || props.status === 'generating',
)
</script>

<template>
  <span
    class="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[0.7rem] font-medium"
    :class="tone"
  >
    <AppIcon
      v-if="isBusy"
      name="spinner"
      class="h-3 w-3 animate-spin"
    />
    <AppIcon v-else-if="status === 'completed'" name="check" class="h-3 w-3" />
    <AppIcon v-else name="alert" class="h-3 w-3" />
    {{ label }}
  </span>
</template>
