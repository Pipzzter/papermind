<script setup lang="ts">
/**
 * DocumentViewer — renders a material by `file_type` (Session 3; DECISIONS D7).
 *
 * A thin dispatcher over four families so each stays simple and the PDF path is
 * unchanged:
 *  - pdf      → delegates to <PdfViewerPane> (paged authed-image viewer + the
 *               PDF-only "Ask about this page"), forwarding its events verbatim;
 *  - image    → authenticated-blob <img>;
 *  - markdown → authenticated-text, rendered XSS-safely into a `.markdown` block;
 *  - text     → authenticated-text in a <pre>.
 *
 * The file/text endpoints are auth-protected and can't be loaded via a bare
 * element (no Authorization header), so non-PDF content is fetched as an
 * authenticated blob/text with a request-id staleness guard + object-URL
 * cleanup, mirroring PdfViewerPane. "Ask about this page" is PDF-only.
 *
 * v4 (07): images share the PDF pane's zoom model via `useDocumentZoom` — same
 * fit-page default, same ±/0 keys, same ctrl-wheel and drag-to-pan — so the two
 * pixel formats behave identically. Markdown/text are unchanged (they reflow).
 */
import { ref, computed, watch, onBeforeUnmount } from 'vue'
import { documentsApi } from '@/api/services'
import { renderStudyMarkdown } from '@/components/study/markdown'
import type { DocumentInfo } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import PdfViewerPane from './PdfViewerPane.vue'
import { CSS_DPI, useDocumentZoom } from './useDocumentZoom'

const props = defineProps<{
  document: DocumentInfo
  /** 0-based current page (v-model:page) — only meaningful for PDFs. */
  page: number
  /** Disable the PDF ask-page button while a generation is streaming. */
  streaming?: boolean
  /** True when the parent has widened the pane to its maximum. */
  maximized?: boolean
}>()

const emit = defineEmits<{
  (e: 'update:page', page: number): void
  (e: 'close'): void
  (e: 'ask-page'): void
  (e: 'toggle-maximize'): void
}>()

const isPdf = computed(() => props.document.file_type === 'pdf')
const isImage = computed(() => props.document.file_type === 'image')

// --- Image zoom (shared model). An uploaded image has no notion of DPI, so it
// is treated as 1 image pixel = 1 CSS pixel: `100%` really is actual size.
const zoom = useDocumentZoom({ storageKey: 'papermind_image_zoom' })
const imageScrollRef = zoom.scrollRef

const imageStyle = computed(() =>
  zoom.displayWidth.value !== null
    ? { width: `${Math.round(zoom.displayWidth.value)}px`, maxWidth: 'none' }
    : { width: '100%', maxWidth: 'none' },
)

/**
 * Loading placeholder box for the image viewer. Same bug and same fix as
 * `PdfViewerPane`'s `SKELETON_STYLE` (fixes-v5 #3c): `h-full` inside a
 * `min-h-full` flex parent resolved to `auto`, so `aspect-ratio` produced a 0x0
 * element and the pane looked empty while the blob downloaded. 3:4 here (a
 * photo/scan), not A4.
 */
const SKELETON_STYLE = {
  width: '28rem',
  maxWidth: '100%',
  minHeight: '18rem',
  aspectRatio: '3 / 4',
} as const
const zoomLabel = computed(() => {
  if (zoom.mode.value.kind === 'fit-page') return 'Fit'
  if (zoom.mode.value.kind === 'fit-width') return 'Width'
  return `${zoom.percent.value}%`
})
function onImageLoad(event: Event) {
  const img = event.target as HTMLImageElement
  zoom.setNatural(img.naturalWidth, img.naturalHeight, CSS_DPI)
}

// --- Non-PDF content (authenticated blob / text) ---------------------------
const loading = ref(false)
const error = ref('')
const imageUrl = ref('')
const textContent = ref('')
const renderedHtml = ref('')
let requestId = 0

function revokeImage() {
  if (imageUrl.value) {
    URL.revokeObjectURL(imageUrl.value)
    imageUrl.value = ''
  }
}

async function loadContent() {
  const doc = props.document
  if (doc.file_type === 'pdf') return // PdfViewerPane owns PDF loading
  const rid = ++requestId
  loading.value = true
  error.value = ''
  try {
    if (doc.file_type === 'image') {
      const url = await documentsApi.getFileObjectUrl(doc.id)
      if (rid !== requestId) {
        URL.revokeObjectURL(url)
        return
      }
      revokeImage()
      imageUrl.value = url
    } else {
      const text = await documentsApi.getFileText(doc.id)
      if (rid !== requestId) return
      textContent.value = text
      renderedHtml.value = doc.file_type === 'markdown' ? renderStudyMarkdown(text) : ''
    }
  } catch (e) {
    if (rid !== requestId) return
    error.value = e instanceof Error ? e.message : 'Failed to load the document.'
  } finally {
    if (rid === requestId) loading.value = false
  }
}

// Reload whenever the document (id or type) changes.
watch(
  () => [props.document.id, props.document.file_type] as const,
  () => {
    revokeImage()
    textContent.value = ''
    renderedHtml.value = ''
    loadContent()
  },
  { immediate: true },
)

onBeforeUnmount(revokeImage)

// --- Open / download the raw file via an authenticated blob ----------------
const actionLoading = ref(false)
const actionError = ref('')

async function openOrDownload(mode: 'open' | 'download') {
  if (actionLoading.value) return
  actionLoading.value = true
  actionError.value = ''
  try {
    const url = await documentsApi.getFileObjectUrl(props.document.id)
    if (mode === 'open') {
      window.open(url, '_blank', 'noopener')
    } else {
      const a = document.createElement('a')
      a.href = url
      a.download = props.document.filename || 'document'
      document.body.appendChild(a)
      a.click()
      a.remove()
    }
    setTimeout(() => URL.revokeObjectURL(url), 60_000)
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : 'Could not load the file.'
  } finally {
    actionLoading.value = false
  }
}
</script>

<template>
  <!-- PDF: delegate to the existing paged viewer, forwarding its events. -->
  <PdfViewerPane
    v-if="isPdf"
    :document="document"
    :page="page"
    :streaming="streaming"
    :maximized="maximized"
    @update:page="(p) => emit('update:page', p)"
    @close="emit('close')"
    @ask-page="emit('ask-page')"
    @toggle-maximize="emit('toggle-maximize')"
  />

  <!-- Non-PDF families (image / markdown / text). -->
  <div v-else class="flex h-full flex-col">
    <div
      class="flex shrink-0 items-center justify-between gap-2 border-b border-line bg-canvas-soft/70 px-3 py-2.5 backdrop-blur-xl"
    >
      <button
        type="button"
        class="inline-flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-sm text-ink-soft transition-colors hover:bg-surface-soft hover:text-ink"
        @click="emit('close')"
      >
        <AppIcon name="arrow-left" class="h-4 w-4" />
        <span class="hidden sm:inline">Materials</span>
      </button>
      <span class="mx-1 min-w-0 flex-1 truncate text-center text-sm font-medium text-ink">
        {{ document.filename }}
      </span>
      <div class="flex shrink-0 items-center gap-1.5">
        <!-- Image zoom cluster (pixel formats only — text reflows). -->
        <div
          v-if="isImage"
          class="flex items-center gap-0.5 rounded-lg border border-line bg-surface p-0.5"
        >
          <button
            type="button"
            class="grid h-7 w-7 place-items-center rounded-md text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink disabled:opacity-30"
            :disabled="!zoom.canZoomOut.value"
            aria-label="Zoom out"
            title="Zoom out"
            @click="zoom.zoomOut()"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" class="h-4 w-4" aria-hidden="true">
              <path d="M5 12h14" />
            </svg>
          </button>
          <button
            type="button"
            class="min-w-[3.25rem] rounded-md px-1 py-1 text-xs font-medium text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink"
            title="Reset zoom"
            aria-label="Reset zoom"
            @click="zoom.reset()"
          >
            {{ zoomLabel }}
          </button>
          <button
            type="button"
            class="grid h-7 w-7 place-items-center rounded-md text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink disabled:opacity-30"
            :disabled="!zoom.canZoomIn.value"
            aria-label="Zoom in"
            title="Zoom in"
            @click="zoom.zoomIn()"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" class="h-4 w-4" aria-hidden="true">
              <path d="M12 5v14M5 12h14" />
            </svg>
          </button>
        </div>

        <div class="flex items-center gap-1 rounded-lg border border-line bg-surface p-0.5">
          <button
            type="button"
            class="grid h-7 w-7 place-items-center rounded-md text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink disabled:opacity-40"
            :disabled="actionLoading"
            title="Open in a new tab"
            aria-label="Open in a new tab"
            @click="openOrDownload('open')"
          >
            <AppIcon :name="actionLoading ? 'spinner' : 'external'" class="h-4 w-4" :class="actionLoading ? 'animate-spin' : ''" />
          </button>
          <button
            type="button"
            class="grid h-7 w-7 place-items-center rounded-md text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink disabled:opacity-40"
            :disabled="actionLoading"
            title="Download"
            aria-label="Download"
            @click="openOrDownload('download')"
          >
            <AppIcon name="download" class="h-4 w-4" />
          </button>
        </div>

        <!-- Widen the whole pane (the parent owns the split). -->
        <button
          type="button"
          class="grid h-8 w-8 place-items-center rounded-lg border border-line bg-surface text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink"
          :title="maximized ? 'Restore pane width' : 'Widen the reading pane'"
          :aria-label="maximized ? 'Restore pane width' : 'Widen the reading pane'"
          :aria-pressed="maximized ? 'true' : 'false'"
          @click="emit('toggle-maximize')"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" class="h-4 w-4" aria-hidden="true">
            <template v-if="maximized">
              <path d="M10 4v6H4M14 20v-6h6" />
              <path d="M4 20l6-6M20 4l-6 6" />
            </template>
            <template v-else>
              <path d="M4 10V4h6M20 14v6h-6" />
              <path d="M4 4l6 6M20 20l-6-6" />
            </template>
          </svg>
        </button>
      </div>
    </div>

    <div
      v-if="actionError"
      class="flex items-center gap-2 border-b border-danger/30 bg-danger/10 px-3 py-1.5 text-xs text-danger"
    >
      <AppIcon name="alert" class="h-3.5 w-3.5 shrink-0" />
      <span class="min-w-0 flex-1">{{ actionError }}</span>
      <button type="button" class="shrink-0 font-medium underline underline-offset-2" @click="actionError = ''">
        Dismiss
      </button>
    </div>

    <!-- Load error -->
    <div v-if="error" class="scroll-thin flex-1 overflow-auto p-3 sm:p-4">
      <div
        class="mx-auto flex max-w-3xl flex-col items-center rounded-xl border border-danger/40 bg-danger/10 px-6 py-10 text-center"
      >
        <AppIcon name="alert" class="h-6 w-6 text-danger" />
        <p class="mt-2 text-sm text-danger">{{ error }}</p>
        <button type="button" class="btn-ghost mt-4 px-4 py-2 text-sm" @click="loadContent()">Retry</button>
      </div>
    </div>

    <!-- Image — its own zoomable, pannable scroll box (same model as the PDF). -->
    <div
      v-else-if="isImage"
      ref="imageScrollRef"
      data-testid="image-viewer"
      class="scroll-thin relative flex-1 overflow-auto bg-canvas-soft outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent/50"
      tabindex="0"
      role="group"
      aria-label="Image view — Ctrl and scroll to zoom, plus and minus keys to step, 0 to fit"
      :class="zoom.isPannable.value ? (zoom.isPanning.value ? 'cursor-grabbing' : 'cursor-grab') : ''"
      @wheel="zoom.onWheel"
      @keydown="zoom.onKeydown"
      @dblclick="zoom.onDoubleClick"
      @pointerdown="zoom.onPointerDown"
    >
      <div class="flex min-h-full w-fit min-w-full items-center justify-center p-3 sm:p-4">
        <img
          v-if="imageUrl"
          :src="imageUrl"
          :alt="document.filename"
          class="h-auto shrink-0 select-none rounded-lg border border-line bg-surface shadow-elevated"
          draggable="false"
          :style="imageStyle"
          @load="onImageLoad"
        />
        <div
          v-else
          data-testid="image-skeleton"
          class="animate-pulse rounded-lg border border-line bg-surface/60"
          :style="SKELETON_STYLE"
        />
      </div>
    </div>

    <!-- Markdown / plain text (reflowing formats — no zoom model needed). -->
    <div v-else class="scroll-thin flex-1 overflow-auto p-3 sm:p-4">
      <div
        v-if="document.file_type === 'markdown'"
        data-testid="markdown-viewer"
        class="markdown mx-auto max-w-3xl"
        v-html="renderedHtml"
      />
      <pre
        v-else
        data-testid="text-viewer"
        class="mx-auto max-w-3xl whitespace-pre-wrap break-words rounded-xl border border-line bg-surface/60 p-4 font-mono text-sm text-ink"
      >{{ textContent }}</pre>
    </div>
  </div>
</template>
