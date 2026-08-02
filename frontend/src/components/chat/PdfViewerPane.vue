<script setup lang="ts">
/**
 * PDF page viewer pane — paged, authenticated, and (v4 · 07) actually zoomable.
 *
 * The file/page-image endpoints are auth-protected and cannot be loaded via a
 * plain <img src> (which can't send the Authorization header), so pages are
 * fetched as authenticated blobs and rendered via object URLs. Kept intact from
 * the original: the monotonic request-id staleness guard (ignore late responses
 * when the user pages quickly), object-URL revocation on change/unmount, the
 * error + retry affordance, prev/next paging, the full-PDF open/download
 * actions and the "Ask about this page" footer with its `canAskPage` gate.
 *
 * What changed: the page used to render as `<img class="w-full max-w-3xl">` —
 * a 768px cap that made an A4 page unreadable on a wide screen with no way to
 * zoom. The cap is gone. `useDocumentZoom` now owns the sizing (fit-page by
 * default, fit-width, or an absolute 25–500% scale) and the pane re-requests the
 * page at a higher server DPI once the reader passes 150%, swapping it in only
 * after it has decoded so the view never flashes empty.
 */
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { documentsApi } from '@/api/services'
import type { DocumentInfo } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import {
  BASE_DPI,
  dpiForScale,
  useDocumentZoom,
  type ZoomMode,
} from './useDocumentZoom'

const props = defineProps<{
  document: DocumentInfo
  /** 0-based current page (v-model:page). */
  page: number
  /** Disable the ask-page button while a generation is streaming. */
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

// ============================================================
// Zoom (shared model — see useDocumentZoom)
// ============================================================
const zoom = useDocumentZoom({ storageKey: 'papermind_pdf_zoom' })
/** Top-level alias so the template's `ref="pageScrollRef"` can bind to it. */
const pageScrollRef = zoom.scrollRef

const pageStyle = computed(() =>
  zoom.displayWidth.value !== null
    ? { width: `${Math.round(zoom.displayWidth.value)}px`, maxWidth: 'none' }
    : { width: '100%', maxWidth: 'none' },
)

/**
 * The loading placeholder's box, as an INLINE style rather than utilities.
 *
 * It used to be `aspect-[1/1.414] h-full max-h-full w-auto` inside a parent that
 * only has `min-h-full` — so `h-full` resolved to `auto`, the flex item's base
 * width with no content was 0, and `aspect-ratio` dutifully made the height 0
 * too. The skeleton rendered at 0x0: for the whole 1-3s render the pane just
 * looked blank, which is a large part of why opening a document felt like
 * nothing happened (fixes-v5 #3c).
 *
 * Driving it from an explicit width (capped at the pane) with `aspect-ratio`
 * deriving the height cannot collapse; `minHeight` is a floor for the degenerate
 * case where the pane is measured at zero width. Inline so it is also assertable
 * — jsdom computes no layout, so a class-list check would prove nothing.
 */
const SKELETON_STYLE = {
  width: '38rem',
  maxWidth: '100%',
  minHeight: '20rem',
  aspectRatio: '1 / 1.414',
} as const

const zoomLabel = computed(() => {
  if (zoom.mode.value.kind === 'fit-page') return 'Fit page'
  if (zoom.mode.value.kind === 'fit-width') return 'Fit width'
  return `${zoom.percent.value}%`
})

const ZOOM_PRESETS: ReadonlyArray<{ label: string; mode: ZoomMode }> = [
  { label: 'Fit page', mode: { kind: 'fit-page' } },
  { label: 'Fit width', mode: { kind: 'fit-width' } },
  { label: '50%', mode: { kind: 'scale', value: 0.5 } },
  { label: '75%', mode: { kind: 'scale', value: 0.75 } },
  { label: '100%', mode: { kind: 'scale', value: 1 } },
  { label: '150%', mode: { kind: 'scale', value: 1.5 } },
  { label: '200%', mode: { kind: 'scale', value: 2 } },
  { label: '400%', mode: { kind: 'scale', value: 4 } },
]

function isActivePreset(mode: ZoomMode): boolean {
  const current = zoom.mode.value
  if (mode.kind !== current.kind) return false
  if (mode.kind === 'scale' && current.kind === 'scale') return mode.value === current.value
  return true
}

const zoomMenuOpen = ref(false)
const zoomMenuRef = ref<HTMLElement | null>(null)

function pickPreset(mode: ZoomMode) {
  zoom.setMode(mode)
  zoomMenuOpen.value = false
}

function onDocumentPointerDown(event: PointerEvent) {
  if (!zoomMenuOpen.value) return
  if (!zoomMenuRef.value?.contains(event.target as Node)) zoomMenuOpen.value = false
}
function onDocumentKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') zoomMenuOpen.value = false
}
onMounted(() => {
  document.addEventListener('pointerdown', onDocumentPointerDown)
  document.addEventListener('keydown', onDocumentKeydown)
})
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', onDocumentPointerDown)
  document.removeEventListener('keydown', onDocumentKeydown)
})

// ============================================================
// Page image (authenticated blob -> object URL)
// ============================================================
const pageImageObjectUrl = ref('')
const pageImageLoading = ref(false)
/** A background DPI upgrade is in flight (the current page stays on screen). */
const upgrading = ref(false)
const pageImageError = ref('')
/** Monotonic guard: any response whose id isn't the latest is discarded. */
let pageImageRequestId = 0
/** DPI the image currently on screen was rendered at. */
const currentDpi = ref(BASE_DPI)

/** DPI the current zoom level deserves (200 / 300 / 400). */
const desiredDpi = computed(() => dpiForScale(zoom.effectiveScale.value))

// --- Full-PDF actions (open in new tab / download) via authenticated blob ---
const pdfActionLoading = ref(false)
const pdfActionError = ref('')

const canPrev = computed(() => props.page > 0)
const canNext = computed(() => props.page < props.document.total_pages - 1)
/** Page image must be loaded (no error, url present) to ask about it. */
const canAskPage = computed(
  () => !!pageImageObjectUrl.value && !pageImageError.value && !props.streaming,
)

function prevPage() {
  if (canPrev.value) emit('update:page', props.page - 1)
}
function nextPage() {
  if (canNext.value) emit('update:page', props.page + 1)
}

function revokePageImage() {
  if (pageImageObjectUrl.value) {
    URL.revokeObjectURL(pageImageObjectUrl.value)
    pageImageObjectUrl.value = ''
  }
}

/** Resolve once the browser has actually decoded `url` (or reject). */
function decodeImage(url: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const probe = new Image()
    probe.onload = () => resolve()
    probe.onerror = () => reject(new Error('Could not decode the page image.'))
    probe.src = url
  })
}

/**
 * Fetch the currently-viewed page as an authenticated blob and expose it as an
 * object URL. `quiet` marks a background quality upgrade: no skeleton, and the
 * existing (lower-DPI) image stays on screen until the new one has decoded.
 */
async function loadPageImage(dpi = desiredDpi.value, quiet = false) {
  const doc = props.document
  const requestId = ++pageImageRequestId
  if (quiet) upgrading.value = true
  else pageImageLoading.value = true
  pageImageError.value = ''
  try {
    const objectUrl = await documentsApi.getPageImageObjectUrl(
      doc.id,
      props.page,
      dpi === BASE_DPI ? undefined : { dpi },
    )
    if (requestId !== pageImageRequestId) {
      // A newer request superseded this one; discard.
      URL.revokeObjectURL(objectUrl)
      return
    }
    if (quiet) {
      // Never swap in an undecoded upgrade — that's what makes a viewer flash.
      await decodeImage(objectUrl)
      if (requestId !== pageImageRequestId) {
        URL.revokeObjectURL(objectUrl)
        return
      }
    }
    revokePageImage()
    pageImageObjectUrl.value = objectUrl
    currentDpi.value = dpi
  } catch (e) {
    if (requestId !== pageImageRequestId) return
    if (quiet) return // an upgrade that failed leaves the readable page alone
    pageImageError.value = e instanceof Error ? e.message : 'Failed to load page.'
  } finally {
    if (requestId === pageImageRequestId) {
      pageImageLoading.value = false
      upgrading.value = false
    }
  }
}

/** Record the decoded page's intrinsic size so the zoom math has real numbers. */
function onPageImageLoad(event: Event) {
  const img = event.target as HTMLImageElement
  zoom.setNatural(img.naturalWidth, img.naturalHeight, currentDpi.value)
}

// Reload the page image whenever the document or page changes. A reader who is
// already zoomed in gets the high-DPI render straight away.
watch(
  () => [props.document.id, props.page] as const,
  () => loadPageImage(desiredDpi.value),
  { immediate: true },
)

// Quality follows the zoom, debounced so a wheel-spin doesn't fire a render per
// frame. The staleness guard inside loadPageImage handles overlapping requests.
let dpiTimer: ReturnType<typeof setTimeout> | undefined
watch(desiredDpi, (dpi) => {
  clearTimeout(dpiTimer)
  if (dpi === currentDpi.value || pageImageError.value) return
  dpiTimer = setTimeout(() => {
    if (desiredDpi.value !== currentDpi.value && !pageImageError.value) {
      loadPageImage(desiredDpi.value, true)
    }
  }, 300)
})

/**
 * Fetch the whole PDF as an authenticated blob and either open it in a new tab
 * or trigger a download. The file endpoint requires the Authorization header, so
 * a plain <a href>/window.open can't be used — we build an object URL and revoke
 * it shortly after (a small delay so the new tab / download has grabbed it).
 */
async function openOrDownloadPdf(mode: 'open' | 'download') {
  if (pdfActionLoading.value) return
  pdfActionLoading.value = true
  pdfActionError.value = ''
  try {
    const url = await documentsApi.getFileObjectUrl(props.document.id)
    if (mode === 'open') {
      window.open(url, '_blank', 'noopener')
    } else {
      const a = document.createElement('a')
      a.href = url
      a.download = props.document.filename || 'document.pdf'
      document.body.appendChild(a)
      a.click()
      a.remove()
    }
    // Revoke after a beat so the browser has consumed the URL.
    setTimeout(() => URL.revokeObjectURL(url), 60_000)
  } catch (e) {
    pdfActionError.value = e instanceof Error ? e.message : 'Could not load the PDF.'
  } finally {
    pdfActionLoading.value = false
  }
}

onBeforeUnmount(() => {
  clearTimeout(dpiTimer)
  revokePageImage()
})
</script>

<template>
  <div class="flex h-full flex-col">
    <!-- ============ Row 1: back · filename · file actions ============ -->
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
        <!-- Full-PDF actions: open in a new tab / download (authenticated blob) -->
        <div class="flex items-center gap-1 rounded-lg border border-line bg-surface p-0.5">
          <button
            type="button"
            class="grid h-7 w-7 place-items-center rounded-md text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink disabled:opacity-40"
            :disabled="pdfActionLoading"
            title="Open full PDF in a new tab"
            aria-label="Open full PDF in a new tab"
            @click="openOrDownloadPdf('open')"
          >
            <AppIcon
              :name="pdfActionLoading ? 'spinner' : 'external'"
              class="h-4 w-4"
              :class="pdfActionLoading ? 'animate-spin' : ''"
            />
          </button>
          <button
            type="button"
            class="grid h-7 w-7 place-items-center rounded-md text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink disabled:opacity-40"
            :disabled="pdfActionLoading"
            title="Download PDF"
            aria-label="Download PDF"
            @click="openOrDownloadPdf('download')"
          >
            <AppIcon name="download" class="h-4 w-4" />
          </button>
        </div>

        <!-- Widen the whole pane (the parent owns the split) -->
        <button
          type="button"
          class="grid h-8 w-8 place-items-center rounded-lg border border-line bg-surface text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink"
          data-testid="pdf-maximize"
          :title="maximized ? 'Restore pane width' : 'Widen the reading pane'"
          :aria-label="maximized ? 'Restore pane width' : 'Widen the reading pane'"
          :aria-pressed="maximized ? 'true' : 'false'"
          @click="emit('toggle-maximize')"
        >
          <!-- collapse / expand (inline: not in the shared AppIcon set) -->
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.75"
            stroke-linecap="round"
            stroke-linejoin="round"
            class="h-4 w-4"
            aria-hidden="true"
          >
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

    <!-- ============ Row 2: paging · zoom ============ -->
    <div
      class="flex shrink-0 items-center justify-between gap-2 border-b border-line bg-canvas-soft/40 px-3 py-1.5"
    >
      <div class="flex items-center gap-1 rounded-lg border border-line bg-surface p-0.5">
        <button
          type="button"
          class="grid h-7 w-7 place-items-center rounded-md text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink disabled:opacity-30 disabled:hover:bg-transparent"
          :disabled="!canPrev"
          aria-label="Previous page"
          @click="prevPage()"
        >
          <AppIcon name="chevron-left" class="h-4 w-4" />
        </button>
        <span class="px-1 font-mono text-xs text-ink-muted">
          {{ page + 1 }} / {{ document.total_pages }}
        </span>
        <button
          type="button"
          class="grid h-7 w-7 place-items-center rounded-md text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink disabled:opacity-30 disabled:hover:bg-transparent"
          :disabled="!canNext"
          aria-label="Next page"
          @click="nextPage()"
        >
          <AppIcon name="chevron-right" class="h-4 w-4" />
        </button>
      </div>

      <!-- Zoom cluster: − · level menu · + -->
      <div
        ref="zoomMenuRef"
        class="relative flex items-center gap-1 rounded-lg border border-line bg-surface p-0.5"
      >
        <button
          type="button"
          class="grid h-7 w-7 place-items-center rounded-md text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink disabled:opacity-30 disabled:hover:bg-transparent"
          data-testid="zoom-out"
          :disabled="!zoom.canZoomOut.value"
          aria-label="Zoom out"
          title="Zoom out"
          @click="zoom.zoomOut()"
        >
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.75"
            stroke-linecap="round"
            class="h-4 w-4"
            aria-hidden="true"
          >
            <path d="M5 12h14" />
          </svg>
        </button>

        <button
          type="button"
          class="min-w-[4.25rem] rounded-md px-1.5 py-1 text-xs font-medium text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink"
          data-testid="zoom-level"
          aria-haspopup="menu"
          :aria-expanded="zoomMenuOpen ? 'true' : 'false'"
          :title="`Zoom: ${zoomLabel}`"
          aria-label="Zoom level"
          @click="zoomMenuOpen = !zoomMenuOpen"
        >
          {{ zoomLabel }}
        </button>

        <button
          type="button"
          class="grid h-7 w-7 place-items-center rounded-md text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink disabled:opacity-30 disabled:hover:bg-transparent"
          data-testid="zoom-in"
          :disabled="!zoom.canZoomIn.value"
          aria-label="Zoom in"
          title="Zoom in"
          @click="zoom.zoomIn()"
        >
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.75"
            stroke-linecap="round"
            class="h-4 w-4"
            aria-hidden="true"
          >
            <path d="M12 5v14M5 12h14" />
          </svg>
        </button>

        <!-- Preset menu -->
        <div
          v-if="zoomMenuOpen"
          class="absolute right-0 top-full z-20 mt-1.5 w-36 overflow-hidden rounded-xl border border-line bg-surface py-1 shadow-elevated"
          role="menu"
        >
          <button
            v-for="preset in ZOOM_PRESETS"
            :key="preset.label"
            type="button"
            role="menuitemradio"
            :aria-checked="isActivePreset(preset.mode) ? 'true' : 'false'"
            class="flex w-full items-center justify-between px-3 py-1.5 text-left text-xs transition-colors hover:bg-surface-hover"
            :class="isActivePreset(preset.mode) ? 'font-semibold text-accent-ink' : 'text-ink-soft'"
            @click="pickPreset(preset.mode)"
          >
            <span>{{ preset.label }}</span>
            <AppIcon v-if="isActivePreset(preset.mode)" name="check" class="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>

    <!-- Full-PDF action error (fetching the blob failed) -->
    <div
      v-if="pdfActionError"
      class="flex items-center gap-2 border-b border-danger/30 bg-danger/10 px-3 py-1.5 text-xs text-danger"
    >
      <AppIcon name="alert" class="h-3.5 w-3.5 shrink-0" />
      <span class="min-w-0 flex-1">{{ pdfActionError }}</span>
      <button
        type="button"
        class="shrink-0 font-medium underline underline-offset-2"
        @click="pdfActionError = ''"
      >
        Dismiss
      </button>
    </div>

    <!-- ============ The page itself ============
         `tabindex` so +/-/0 work when the pane has focus; ctrl/⌘+wheel zooms
         around the cursor; dragging pans once the page overflows the box. -->
    <div
      ref="pageScrollRef"
      class="scroll-thin relative flex-1 overflow-auto bg-canvas-soft outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent/50"
      data-testid="pdf-scroll"
      tabindex="0"
      role="group"
      aria-label="Page view — Ctrl and scroll to zoom, plus and minus keys to step, 0 to fit"
      :class="zoom.isPannable.value ? (zoom.isPanning.value ? 'cursor-grabbing' : 'cursor-grab') : ''"
      @wheel="zoom.onWheel"
      @keydown="zoom.onKeydown"
      @dblclick="zoom.onDoubleClick"
      @pointerdown="zoom.onPointerDown"
    >
      <div class="flex min-h-full w-fit min-w-full items-center justify-center p-3 sm:p-4">
        <!-- Error loading the page image -->
        <div
          v-if="pageImageError"
          class="flex w-full max-w-md flex-col items-center rounded-xl border border-danger/40 bg-danger/10 px-6 py-10 text-center"
        >
          <AppIcon name="alert" class="h-6 w-6 text-danger" />
          <p class="mt-2 text-sm text-danger">{{ pageImageError }}</p>
          <button type="button" class="btn-ghost mt-4 px-4 py-2 text-sm" @click="loadPageImage()">
            Retry
          </button>
        </div>

        <!-- Loading skeleton (A4 proportions so the box doesn't jump).
             Sized inline — see SKELETON_STYLE for why. -->
        <div
          v-else-if="pageImageLoading && !pageImageObjectUrl"
          class="animate-pulse rounded-lg border border-line bg-surface/60"
          :style="SKELETON_STYLE"
          data-testid="pdf-skeleton"
        />

        <!-- Page image (authenticated object URL). No max-width cap: the zoom
             model owns the width, and a frame keeps the page legible against
             both canvases. -->
        <img
          v-else-if="pageImageObjectUrl"
          :src="pageImageObjectUrl"
          :alt="`Page ${page + 1} of ${document.filename}`"
          class="h-auto shrink-0 select-none rounded-lg border border-line bg-surface shadow-elevated transition-opacity"
          data-testid="pdf-page-image"
          draggable="false"
          :style="pageStyle"
          :class="pageImageLoading ? 'opacity-60' : 'opacity-100'"
          @load="onPageImageLoad"
        />
      </div>

      <!-- Quiet high-DPI upgrade in flight -->
      <div
        v-if="upgrading"
        class="pointer-events-none absolute right-3 top-3 inline-flex items-center gap-1.5 rounded-full border border-line bg-surface/90 px-2.5 py-1 text-[0.7rem] text-ink-muted shadow-soft backdrop-blur"
      >
        <AppIcon name="spinner" class="h-3 w-3 animate-spin" />
        Sharpening
      </div>
    </div>

    <div class="shrink-0 border-t border-line bg-canvas-soft/60 px-3 py-2.5">
      <button
        type="button"
        class="btn-ghost w-full py-2.5 text-sm disabled:cursor-not-allowed disabled:opacity-50"
        :disabled="!canAskPage"
        @click="emit('ask-page')"
      >
        <AppIcon name="chat" class="h-4 w-4" />
        Ask about this page
      </button>
    </div>
  </div>
</template>
