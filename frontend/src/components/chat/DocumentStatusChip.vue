<script setup lang="ts">
/**
 * Ingestion status chip for a document row in the materials tree.
 *
 * States (see parallel-plan/INGESTION-API.md):
 *  - pending    → queued clock chip ("Queued").
 *  - processing → spinner + "Processing X/Y" with a percent (page_count known),
 *                 or just "Processing…" until the worker opens the PDF.
 *  - completed  → a brief success checkmark that fades out (handled by the
 *                 parent via a timed unmount); may carry a partial-failure
 *                 warning tooltip when error_message is set.
 *  - failed     → red chip + tooltip with the error_message + a Retry action
 *                 that re-runs ingestion.
 *
 * Emits `retry` for failed docs; the parent calls the re-ingest endpoint.
 */
import { computed } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import type { DocumentInfo } from '@/types'

const props = defineProps<{
  doc: DocumentInfo
  /** Disable the retry button while a re-ingest request is in flight. */
  retrying?: boolean
}>()

const emit = defineEmits<{ (e: 'retry'): void }>()

const total = computed(() => props.doc.page_count ?? props.doc.total_pages ?? 0)
const processed = computed(() => props.doc.pages_processed ?? 0)
const percent = computed(() => {
  if (!total.value) return 0
  return Math.min(100, Math.round((processed.value / total.value) * 100))
})
/** A `completed` doc can still carry a partial-failure warning message. */
const hasWarning = computed(
  () => props.doc.status === 'completed' && !!props.doc.error_message,
)
</script>

<template>
  <!-- ===================== Pending (queued) ===================== -->
  <span
    v-if="doc.status === 'pending'"
    class="inline-flex shrink-0 items-center gap-1 rounded-full border border-line bg-surface-soft px-1.5 py-0.5 text-[0.65rem] font-medium text-ink-muted"
    title="Queued for processing"
  >
    <AppIcon name="clock" class="h-3 w-3" />
    Queued
  </span>

  <!-- ===================== Processing ===================== -->
  <span
    v-else-if="doc.status === 'processing'"
    class="inline-flex shrink-0 items-center gap-1 rounded-full border border-accent/30 bg-accent/10 px-1.5 py-0.5 text-[0.65rem] font-medium text-accent-ink"
    :title="
      doc.page_count
        ? `Processing page ${processed} of ${total} (${percent}%)`
        : 'Processing…'
    "
  >
    <AppIcon name="spinner" class="h-3 w-3 animate-spin" />
    <template v-if="doc.page_count">Processing {{ processed }}/{{ total }} · {{ percent }}%</template>
    <template v-else>Processing…</template>
  </span>

  <!-- ===================== Completed (with optional partial-failure warning) ===================== -->
  <span
    v-else-if="doc.status === 'completed' && hasWarning"
    class="inline-flex shrink-0 items-center gap-1 rounded-full border border-warn/40 bg-warn/10 px-1.5 py-0.5 text-[0.65rem] font-medium text-warn"
    :title="doc.error_message ?? 'Some pages were skipped'"
  >
    <AppIcon name="alert" class="h-3 w-3" />
    Partial
  </span>
  <span
    v-else-if="doc.status === 'completed'"
    class="inline-flex shrink-0 items-center gap-1 rounded-full border border-success/40 bg-success/10 px-1.5 py-0.5 text-[0.65rem] font-medium text-success"
    title="Ready to chat"
  >
    <AppIcon name="check" class="h-3 w-3" />
    Ready
  </span>

  <!-- ===================== Failed (red chip + tooltip + retry) ===================== -->
  <span
    v-else-if="doc.status === 'failed'"
    class="inline-flex shrink-0 items-center gap-1 rounded-full border border-danger/40 bg-danger/10 py-0.5 pl-1.5 pr-0.5 text-[0.65rem] font-medium text-danger"
    :title="doc.error_message ?? 'Ingestion failed'"
  >
    <AppIcon name="alert" class="h-3 w-3" />
    Failed
    <button
      type="button"
      class="ml-0.5 inline-flex items-center gap-0.5 rounded-full bg-danger/15 px-1.5 py-0.5 font-semibold text-danger transition-colors hover:bg-danger/25 disabled:opacity-50"
      :disabled="retrying"
      :aria-label="`Retry processing ${doc.filename}`"
      @click.stop="emit('retry')"
    >
      <AppIcon :name="retrying ? 'spinner' : 'refresh'" class="h-3 w-3" :class="retrying ? 'animate-spin' : ''" />
      Retry
    </button>
  </span>
</template>