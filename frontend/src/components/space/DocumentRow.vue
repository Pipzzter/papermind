<script setup lang="ts">
/**
 * DocumentRow — one material row on the Space page's Materials tab (PRODUCT §4.8,
 * DECISIONS D5). Unlike the chat tree's leaf rows, every row surfaces attribution:
 * the uploader `UserChip` ("who added this") + a relative date, alongside the page
 * count and the ingestion `DocumentStatusChip`.
 *
 * Clicking the (completed) document selects it for the right-pane preview. Row
 * actions (move / delete, plus re-ingest via the status chip's Retry) are shown
 * only to members/owners (`canManage`); the backend still enforces per-document
 * permission and any 403 is surfaced by the parent as a toast.
 *
 * The uploader `UserChip` is a RouterLink to the profile, so it lives OUTSIDE the
 * filename <button> (no nested interactive elements) on the row's second line.
 */
import { computed } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import UserChip from '@/components/ui/UserChip.vue'
import DocumentStatusChip from '@/components/chat/DocumentStatusChip.vue'
import { relativeTime } from './time'
import type { DocumentInfo } from '@/types'

const props = withDefaults(
  defineProps<{
    doc: DocumentInfo
    /** Currently selected in the preview pane. */
    active?: boolean
    /** Whether the caller may move/delete/re-ingest (owner or member). */
    canManage?: boolean
    /** Disable re-ingest retry while a request is in flight. */
    retrying?: boolean
  }>(),
  { active: false, canManage: false, retrying: false },
)

const emit = defineEmits<{
  (e: 'select', doc: DocumentInfo): void
  (e: 'move', doc: DocumentInfo): void
  (e: 'delete', doc: DocumentInfo): void
  (e: 'reingest', doc: DocumentInfo): void
}>()

const uploadedAgo = computed(() => relativeTime(props.doc.uploaded_at))
/** Show the ingestion chip only when not cleanly completed (matches the chat tree). */
const showStatus = computed(
  () => props.doc.status !== 'completed' || !!props.doc.error_message,
)

function onSelect() {
  if (props.doc.status !== 'completed') return
  emit('select', props.doc)
}
</script>

<template>
  <div
    data-testid="doc-row"
    class="group/doc relative flex items-start gap-1 rounded-lg pl-2 pr-1 transition-colors"
    :class="active ? 'bg-accent/15 ring-1 ring-inset ring-accent/40' : 'hover:bg-surface-soft'"
  >
    <div class="min-w-0 flex-1">
      <!-- Line 1: filename (click → preview) -->
      <button
        type="button"
        class="flex w-full min-w-0 items-center gap-2 pt-2 text-left disabled:cursor-default"
        :disabled="doc.status !== 'completed'"
        :title="
          doc.status === 'completed'
            ? 'Preview this material'
            : doc.status === 'failed'
              ? 'Processing failed — retry to make this document available.'
              : 'Still processing — you can preview it once ingestion completes.'
        "
        @click="onSelect"
      >
        <span class="grid h-5 w-5 shrink-0 place-items-center text-ink-muted">
          <AppIcon name="file" class="h-4 w-4" />
        </span>
        <span
          class="flex min-w-0 flex-1 items-center gap-1.5 truncate text-sm"
          :class="[
            active ? '!text-ink' : '',
            doc.status === 'completed' ? 'text-ink-soft group-hover/doc:text-ink' : 'text-ink-muted',
          ]"
        >
          <span class="truncate">{{ doc.filename }}</span>
          <AppIcon
            v-if="doc.is_global"
            name="globe"
            class="h-3 w-3 shrink-0 text-ink-faint"
            title="Shared with everyone"
          />
        </span>
      </button>

      <!-- Line 2: attribution + date + pages + status (indented under the filename) -->
      <div class="flex flex-wrap items-center gap-x-2 gap-y-1 pb-2 pl-7 pt-1 text-xs text-ink-faint">
        <UserChip :user="doc.uploaded_by ?? null" size="xs" />
        <template v-if="uploadedAgo">
          <span aria-hidden="true">·</span>
          <span :title="doc.uploaded_at">{{ uploadedAgo }}</span>
        </template>
        <span aria-hidden="true">·</span>
        <span>{{ doc.total_pages }} page{{ doc.total_pages === 1 ? '' : 's' }}</span>
        <DocumentStatusChip
          v-if="showStatus"
          :doc="doc"
          :retrying="retrying"
          @retry="emit('reingest', doc)"
        />
      </div>
    </div>

    <!-- Row actions (reveal on hover / focus) -->
    <div
      v-if="canManage"
      class="mt-1.5 flex shrink-0 items-center gap-0.5 opacity-0 transition-opacity group-hover/doc:opacity-100 focus-within:opacity-100"
    >
      <button
        type="button"
        class="grid h-6 w-6 place-items-center rounded text-ink-faint transition-colors hover:bg-surface-hover hover:text-accent-soft"
        title="Move to…"
        aria-label="Move document to another folder"
        @click.stop="emit('move', doc)"
      >
        <AppIcon name="move" class="h-3.5 w-3.5" />
      </button>
      <button
        type="button"
        class="grid h-6 w-6 place-items-center rounded text-ink-faint transition-colors hover:bg-surface-hover hover:text-danger"
        title="Delete document"
        aria-label="Delete document"
        @click.stop="emit('delete', doc)"
      >
        <AppIcon name="trash" class="h-3.5 w-3.5" />
      </button>
    </div>
  </div>
</template>
