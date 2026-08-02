<script setup lang="ts">
/**
 * DocumentRow — one material row on the Space page's Materials tab (PRODUCT §4.8,
 * DECISIONS D5). Unlike the chat tree's leaf rows, every row surfaces attribution:
 * the uploader `UserChip` ("who added this") + a relative date, alongside the page
 * count and the ingestion `DocumentStatusChip`.
 *
 * **The whole row is the click target** (fixes-v5 #3a). It used to be only line 1
 * (icon + filename, ~26px of a ~54px row); line 2 was inert markup, so a user
 * aiming at the middle of the row hit nothing and clicked again — which read as
 * "documents need a double click". Worse, that dead half held a `UserChip`
 * RouterLink that navigated *off* the Space page.
 *
 * The wrapper is a `div[role="button"]` rather than a real `<button>` on purpose:
 * line 2 legitimately contains its own controls (the status chip's Retry, and the
 * visibility toggle), and a `<button>` inside a `<button>` is invalid HTML. Every
 * nested control uses `@click.stop`, and the keyboard handlers are `.self`-scoped
 * so Enter/Space on a nested control never also opens the document. The uploader
 * chip renders with `:link="false"` for the same reason.
 *
 * Nothing is `disabled` any more (#3d). Ingestion is async and polled, so a
 * freshly uploaded document used to be un-openable — silently — for its whole
 * ingestion window, and a `failed` one forever. Now every row answers a click:
 * completed → open, failed → re-ingest, pending/processing → an inline hint.
 */
import { computed, onBeforeUnmount, ref } from 'vue'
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
    /**
     * Whether the caller may flip `is_global` on THIS document. The backend
     * allows exactly the document owner or the space owner, and only in a public
     * space (ORCHESTRATOR C2) — anything else would render a control that 403s.
     */
    canToggleVisibility?: boolean
  }>(),
  { active: false, canManage: false, retrying: false, canToggleVisibility: false },
)

const emit = defineEmits<{
  (e: 'select', doc: DocumentInfo): void
  (e: 'move', doc: DocumentInfo): void
  (e: 'delete', doc: DocumentInfo): void
  (e: 'reingest', doc: DocumentInfo): void
  (e: 'toggle-visibility', doc: DocumentInfo): void
}>()

const uploadedAgo = computed(() => relativeTime(props.doc.uploaded_at))
/** Show the ingestion chip only when not cleanly completed (matches the chat tree). */
const showStatus = computed(
  () => props.doc.status !== 'completed' || !!props.doc.error_message,
)

const isReady = computed(() => props.doc.status === 'completed')
const isFailed = computed(() => props.doc.status === 'failed')
/** Queued or mid-ingestion: openable soon, but not yet. */
const isWaiting = computed(() => !isReady.value && !isFailed.value)

/**
 * Inline, row-local feedback for a click that could not open the document. A
 * toast would fire from a corner of the screen; the answer belongs where the
 * click was. `aria-live` announces it without stealing focus.
 */
const hint = ref('')
let hintTimer: ReturnType<typeof setTimeout> | null = null
function flashHint(message: string) {
  hint.value = message
  if (hintTimer) clearTimeout(hintTimer)
  hintTimer = setTimeout(() => {
    hint.value = ''
  }, 4000)
}
onBeforeUnmount(() => {
  if (hintTimer) clearTimeout(hintTimer)
})

/**
 * C2's frozen label + help text, verbatim, plus what a click will do. Keep the
 * help sentence exactly as written — it is shared with `UploadModal` on purpose,
 * so the two places that talk about visibility never drift apart.
 */
const visibilityTitle = computed(() =>
  props.doc.is_global
    ? 'Visible to visitors. Anyone browsing this public space can see it, without joining. Click to restrict it to members.'
    : 'Members only. Everyone who joins this space can see it. Click to make it visible to visitors.',
)

const rowTitle = computed(() => {
  if (isReady.value) return 'Preview this material'
  if (isFailed.value) return 'Processing failed — click to retry.'
  return 'Still processing — you can open it when ingestion finishes.'
})

function onActivate() {
  if (isReady.value) {
    emit('select', props.doc)
    return
  }
  if (isFailed.value) {
    // Route the click straight at the action the user actually wants rather
    // than doing nothing behind a `disabled` attribute.
    if (props.canManage && !props.retrying) emit('reingest', props.doc)
    else flashHint('Processing failed — ask the space owner to retry it.')
    return
  }
  flashHint('Still processing — you can open it when ingestion finishes.')
}
</script>

<template>
  <div
    data-testid="doc-row"
    role="button"
    tabindex="0"
    class="group/doc relative flex items-start gap-1 rounded-lg pl-2 pr-1 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent/50"
    :class="[
      active ? 'bg-accent/15 ring-1 ring-inset ring-accent/40' : 'hover:bg-surface-soft',
      isWaiting ? 'cursor-not-allowed' : 'cursor-pointer',
    ]"
    :aria-disabled="isWaiting ? 'true' : undefined"
    :aria-label="doc.filename"
    :title="rowTitle"
    @click="onActivate"
    @keydown.enter.self.prevent="onActivate"
    @keydown.space.self.prevent="onActivate"
  >
    <div class="min-w-0 flex-1">
      <!-- Line 1: filename -->
      <div class="flex w-full min-w-0 items-center gap-2 pt-2">
        <span class="grid h-5 w-5 shrink-0 place-items-center text-ink-muted">
          <AppIcon name="file" class="h-4 w-4" />
        </span>
        <span
          class="flex min-w-0 flex-1 items-center gap-1.5 truncate text-sm"
          :class="[
            active ? '!text-ink' : '',
            isReady ? 'text-ink-soft group-hover/doc:text-ink' : 'text-ink-muted',
          ]"
        >
          <span class="truncate">{{ doc.filename }}</span>

          <!-- Visibility: a real toggle for the actors the backend allows,
               a read-only marker for everyone else. -->
          <button
            v-if="canToggleVisibility"
            type="button"
            data-testid="visibility-toggle"
            class="grid h-5 w-5 shrink-0 place-items-center rounded transition-colors hover:bg-surface-hover"
            :class="doc.is_global ? 'text-accent-soft' : 'text-ink-faint'"
            :aria-pressed="doc.is_global"
            :aria-label="doc.is_global ? 'Visible to visitors' : 'Members only'"
            :title="visibilityTitle"
            @click.stop="emit('toggle-visibility', doc)"
            @keydown.enter.stop
            @keydown.space.stop
          >
            <AppIcon :name="doc.is_global ? 'globe' : 'users'" class="h-3 w-3" />
          </button>
          <AppIcon
            v-else-if="doc.is_global"
            name="globe"
            class="h-3 w-3 shrink-0 text-ink-faint"
            title="Visible to visitors. Anyone browsing this public space can see it, without joining."
          />
        </span>
      </div>

      <!-- Line 2: attribution + date + pages + status. Part of the click target
           now, so the chip is NOT a link (no navigation from inside a row). -->
      <div class="flex flex-wrap items-center gap-x-2 gap-y-1 pb-2 pl-7 pt-1 text-xs text-ink-faint">
        <UserChip :user="doc.uploaded_by ?? null" size="xs" :link="false" />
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

      <p
        v-if="hint"
        data-testid="doc-hint"
        role="status"
        aria-live="polite"
        class="pb-2 pl-7 text-xs text-ink-muted"
      >
        {{ hint }}
      </p>
    </div>

    <!-- Row actions (reveal on hover / focus). `@click.stop` keeps them from
         also opening the document now that the whole row is the target. -->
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
        @keydown.enter.stop
        @keydown.space.stop
      >
        <AppIcon name="move" class="h-3.5 w-3.5" />
      </button>
      <button
        type="button"
        class="grid h-6 w-6 place-items-center rounded text-ink-faint transition-colors hover:bg-surface-hover hover:text-danger"
        title="Delete document"
        aria-label="Delete document"
        @click.stop="emit('delete', doc)"
        @keydown.enter.stop
        @keydown.space.stop
      >
        <AppIcon name="trash" class="h-3.5 w-3.5" />
      </button>
    </div>
  </div>
</template>
