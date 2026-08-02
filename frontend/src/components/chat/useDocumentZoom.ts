/**
 * useDocumentZoom — the zoom model behind the chat document viewer (v4 · 07).
 *
 * The old PDF pane rendered `<img class="mx-auto w-full max-w-3xl">`: a hard
 * 768px cap that made an A4 page unreadable on any modern display and offered no
 * zoom at all. This replaces it with a real zoom model shared by the PDF pane and
 * the image branch of `DocumentViewer`:
 *
 *   fit-page   the WHOLE page fits the viewport box (the default — "represent a
 *              full A4 page correctly on screen" means all of it, not the top
 *              third)
 *   fit-width  the page spans the pane, height scrolls
 *   scale      an absolute zoom clamped to 0.25 – 5
 *
 * ## Why `scale: 1` is not `naturalWidth`
 *
 * The backend renders PDF pages at 200 DPI, so an A4 page arrives as ~1654×2339
 * device pixels. Painting that 1:1 into CSS pixels would make "100%" a poster
 * (17 inches wide). CSS reckons in 96 px per inch, so actual size is
 *
 *     cssWidth = naturalWidth * (96 / renderDpi) * scale
 *
 * which lands a 200-DPI A4 page at 1654 * 96/200 = 794 CSS px — exactly A4 at
 * the browser's own idea of an inch. The extra device pixels are headroom to
 * zoom into, which is the whole point of asking the server for 300 DPI once the
 * reader passes 150%.
 */
import { computed, nextTick, onBeforeUnmount, ref, watch, type Ref } from 'vue'

export type ZoomMode =
  | { kind: 'fit-width' }
  | { kind: 'fit-page' }
  | { kind: 'scale'; value: number }

/** Hard clamp on absolute zoom (07 §3). */
export const MIN_SCALE = 0.25
export const MAX_SCALE = 5
/** The ladder `−` / `+` walk. Clamped to [MIN_SCALE, MAX_SCALE] at the ends. */
export const SCALE_STEPS: readonly number[] = [0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4, 5]
/** CSS reference resolution — 1 CSS inch is 96 CSS px, by spec. */
export const CSS_DPI = 96
/** The DPI the page-image endpoint renders at unless asked otherwise. */
export const BASE_DPI = 200
/** Padding around the page inside the scroll box (`p-3 sm:p-4` ⇒ 2 × 16). */
export const DEFAULT_GUTTER = 32

export function clampScale(value: number): number {
  if (!Number.isFinite(value)) return 1
  return Math.min(MAX_SCALE, Math.max(MIN_SCALE, value))
}

/** Actual-size CSS width of a `naturalW`-wide image rendered at `dpi`. */
export function cssWidthAtScale(naturalW: number, dpi: number, scale: number): number {
  const safeDpi = dpi > 0 ? dpi : BASE_DPI
  return (naturalW * CSS_DPI * scale) / safeDpi
}

/**
 * The CSS width the page should render at — pure so the arithmetic is unit
 * testable without a DOM (see `PdfViewerPane.spec.ts`).
 */
export function computeDisplayWidth(input: {
  mode: ZoomMode
  /** Scroll-container client box, gutters INCLUDED. */
  containerW: number
  containerH: number
  /** Intrinsic image size; 0 while the image hasn't decoded yet. */
  naturalW: number
  naturalH: number
  /** DPI the current image was rendered at (200 unless upgraded). */
  dpi?: number
  gutter?: number
}): number {
  const gutter = input.gutter ?? 0
  const availW = Math.max(1, input.containerW - gutter)
  const availH = Math.max(1, input.containerH - gutter)
  if (input.naturalW <= 0 || input.naturalH <= 0) return availW
  if (input.mode.kind === 'fit-width') return availW
  if (input.mode.kind === 'fit-page') {
    return Math.min(availW, availH * (input.naturalW / input.naturalH))
  }
  return cssWidthAtScale(input.naturalW, input.dpi ?? BASE_DPI, clampScale(input.mode.value))
}

function readStoredMode(key: string, fallback: ZoomMode): ZoomMode {
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return fallback
    const parsed: unknown = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object') return fallback
    const kind = (parsed as { kind?: unknown }).kind
    if (kind === 'fit-width' || kind === 'fit-page') return { kind }
    if (kind === 'scale') {
      const value = (parsed as { value?: unknown }).value
      if (typeof value === 'number' && Number.isFinite(value)) {
        return { kind: 'scale', value: clampScale(value) }
      }
    }
  } catch {
    /* unreadable / disabled storage — fall through to the default */
  }
  return fallback
}

export interface UseDocumentZoomOptions {
  /** localStorage key the mode persists to. Omit to disable persistence. */
  storageKey?: string
  /** Padding inside the scroll box, subtracted from the available area. */
  gutter?: number
  /** Mode used when nothing is stored. Defaults to fit-page. */
  defaultMode?: ZoomMode
}

export interface DocumentZoom {
  /** Bind to the scrolling element that wraps the page. */
  scrollRef: Ref<HTMLElement | null>
  mode: Ref<ZoomMode>
  /** CSS width the page renders at, or null before the first measurement. */
  displayWidth: Ref<number | null>
  /** Zoom actually on screen, as a multiple of actual size. */
  effectiveScale: Ref<number>
  /** `effectiveScale` as a rounded percentage, for the toolbar label. */
  percent: Ref<number>
  /** True when the page overflows the box on either axis (pan is live). */
  isPannable: Ref<boolean>
  isPanning: Ref<boolean>
  canZoomIn: Ref<boolean>
  canZoomOut: Ref<boolean>
  /** Record the decoded image's intrinsic size and the DPI it came from. */
  setNatural(width: number, height: number, dpi?: number): void
  setMode(next: ZoomMode): void
  setScale(value: number): void
  zoomIn(): void
  zoomOut(): void
  /** Back to the fit-page default. */
  reset(): void
  /** Re-read the container box (call after a pane drag). */
  measure(): void
  onWheel(event: WheelEvent): void
  onKeydown(event: KeyboardEvent): void
  onDoubleClick(): void
  onPointerDown(event: PointerEvent): void
}

export function useDocumentZoom(options: UseDocumentZoomOptions = {}): DocumentZoom {
  const gutter = options.gutter ?? DEFAULT_GUTTER
  const fallback: ZoomMode = options.defaultMode ?? { kind: 'fit-page' }

  const mode = ref<ZoomMode>(
    options.storageKey ? readStoredMode(options.storageKey, fallback) : fallback,
  )

  const scrollRef = ref<HTMLElement | null>(null)
  const containerW = ref(0)
  const containerH = ref(0)
  const naturalW = ref(0)
  const naturalH = ref(0)
  const dpi = ref(BASE_DPI)
  const isPanning = ref(false)
  const overflowing = ref(false)

  // --- persistence ---------------------------------------------------------
  if (options.storageKey) {
    const key = options.storageKey
    watch(
      mode,
      (next) => {
        try {
          localStorage.setItem(key, JSON.stringify(next))
        } catch {
          /* ignore storage failures (private mode, quota) */
        }
      },
      { deep: true },
    )
  }

  // --- measurement ---------------------------------------------------------
  function measure() {
    const el = scrollRef.value
    if (!el) return
    containerW.value = el.clientWidth
    containerH.value = el.clientHeight
    refreshOverflow()
  }

  function refreshOverflow() {
    const el = scrollRef.value
    if (!el) {
      overflowing.value = false
      return
    }
    overflowing.value = el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1
  }

  let observer: ResizeObserver | null = null
  watch(scrollRef, (el) => {
    observer?.disconnect()
    observer = null
    if (!el || typeof ResizeObserver === 'undefined') {
      if (el) measure()
      return
    }
    observer = new ResizeObserver(() => measure())
    observer.observe(el)
    measure()
  })
  onBeforeUnmount(() => {
    observer?.disconnect()
    observer = null
  })

  function setNatural(width: number, height: number, nextDpi = BASE_DPI) {
    if (width > 0 && height > 0) {
      naturalW.value = width
      naturalH.value = height
    }
    if (nextDpi > 0) dpi.value = nextDpi
    measure()
  }

  // --- derived sizes -------------------------------------------------------
  const displayWidth = computed<number | null>(() => {
    if (containerW.value <= 0) return null
    return computeDisplayWidth({
      mode: mode.value,
      containerW: containerW.value,
      containerH: containerH.value,
      naturalW: naturalW.value,
      naturalH: naturalH.value,
      dpi: dpi.value,
      gutter,
    })
  })

  const effectiveScale = computed(() => {
    if (naturalW.value <= 0) {
      return mode.value.kind === 'scale' ? clampScale(mode.value.value) : 1
    }
    const width = displayWidth.value
    if (width === null) {
      return mode.value.kind === 'scale' ? clampScale(mode.value.value) : 1
    }
    return (width * dpi.value) / (naturalW.value * CSS_DPI)
  })

  const percent = computed(() => Math.round(effectiveScale.value * 100))
  const canZoomIn = computed(() => effectiveScale.value < MAX_SCALE - 1e-6)
  const canZoomOut = computed(() => effectiveScale.value > MIN_SCALE + 1e-6)
  const isPannable = computed(() => overflowing.value)

  // The page resizes whenever the mode or the box does; re-derive overflow so
  // the grab cursor and the pan handler agree with what's on screen.
  watch([displayWidth, () => mode.value.kind], () => {
    nextTick(refreshOverflow)
  })

  // --- zoom actions --------------------------------------------------------
  function setMode(next: ZoomMode) {
    mode.value = next.kind === 'scale' ? { kind: 'scale', value: clampScale(next.value) } : next
  }

  function setScale(value: number) {
    setMode({ kind: 'scale', value })
  }

  function zoomIn() {
    const current = effectiveScale.value
    const next = SCALE_STEPS.find((s) => s > current + 1e-4)
    setScale(next ?? MAX_SCALE)
  }

  function zoomOut() {
    const current = effectiveScale.value
    const lower = SCALE_STEPS.filter((s) => s < current - 1e-4)
    setScale(lower[lower.length - 1] ?? MIN_SCALE)
  }

  function reset() {
    setMode({ kind: 'fit-page' })
  }

  /**
   * Zoom while keeping the document point under the cursor pinned there: record
   * the content-space coordinate, apply the zoom, then re-scroll so the same
   * coordinate lands back under the pointer.
   */
  function zoomAtPoint(clientX: number, clientY: number, nextScale: number) {
    const el = scrollRef.value
    const before = displayWidth.value
    if (!el || before === null || before <= 0) {
      setScale(nextScale)
      return
    }
    const rect = el.getBoundingClientRect()
    const offsetX = clientX - rect.left
    const offsetY = clientY - rect.top
    const contentX = el.scrollLeft + offsetX
    const contentY = el.scrollTop + offsetY

    setScale(nextScale)

    nextTick(() => {
      const after = displayWidth.value
      if (after === null || before <= 0) return
      const ratio = after / before
      el.scrollLeft = contentX * ratio - offsetX
      el.scrollTop = contentY * ratio - offsetY
      refreshOverflow()
    })
  }

  // --- interactions --------------------------------------------------------
  function onWheel(event: WheelEvent) {
    if (!event.ctrlKey && !event.metaKey) return
    // Stop the browser's own page zoom — this gesture belongs to the document.
    event.preventDefault()
    const factor = Math.exp(-event.deltaY / 300)
    zoomAtPoint(event.clientX, event.clientY, clampScale(effectiveScale.value * factor))
  }

  function onKeydown(event: KeyboardEvent) {
    if (event.altKey) return
    if (event.key === '+' || event.key === '=') {
      event.preventDefault()
      zoomIn()
    } else if (event.key === '-' || event.key === '_') {
      event.preventDefault()
      zoomOut()
    } else if (event.key === '0') {
      event.preventDefault()
      reset()
    }
  }

  /** Double-click flips between "see the whole page" and "read the fine print". */
  function onDoubleClick() {
    if (mode.value.kind === 'scale' && mode.value.value > 1.5) reset()
    else setScale(2)
  }

  // --- drag to pan ---------------------------------------------------------
  let panStart: { x: number; y: number; left: number; top: number } | null = null

  function onPointerMove(event: PointerEvent) {
    const el = scrollRef.value
    if (!el || !panStart) return
    el.scrollLeft = panStart.left - (event.clientX - panStart.x)
    el.scrollTop = panStart.top - (event.clientY - panStart.y)
  }

  function endPan(event: PointerEvent) {
    const el = scrollRef.value
    isPanning.value = false
    panStart = null
    if (el?.hasPointerCapture?.(event.pointerId)) el.releasePointerCapture(event.pointerId)
    window.removeEventListener('pointermove', onPointerMove)
    window.removeEventListener('pointerup', endPan)
    window.removeEventListener('pointercancel', endPan)
  }

  function onPointerDown(event: PointerEvent) {
    const el = scrollRef.value
    if (!el || event.button !== 0 || !overflowing.value) return
    // Let real controls (buttons/links) keep their clicks.
    if ((event.target as HTMLElement | null)?.closest('button, a, select, input')) return
    isPanning.value = true
    panStart = { x: event.clientX, y: event.clientY, left: el.scrollLeft, top: el.scrollTop }
    el.setPointerCapture?.(event.pointerId)
    window.addEventListener('pointermove', onPointerMove)
    window.addEventListener('pointerup', endPan)
    window.addEventListener('pointercancel', endPan)
  }

  onBeforeUnmount(() => {
    window.removeEventListener('pointermove', onPointerMove)
    window.removeEventListener('pointerup', endPan)
    window.removeEventListener('pointercancel', endPan)
  })

  return {
    scrollRef,
    mode,
    displayWidth,
    effectiveScale,
    percent,
    isPannable,
    isPanning,
    canZoomIn,
    canZoomOut,
    setNatural,
    setMode,
    setScale,
    zoomIn,
    zoomOut,
    reset,
    measure,
    onWheel,
    onKeydown,
    onDoubleClick,
    onPointerDown,
  }
}

/**
 * DPI to request the page image at for a given on-screen zoom. Staying at the
 * 200-DPI default below 150% keeps the common case byte-identical to before;
 * past that the extra pixels are what make zooming worth doing. Clamped to the
 * endpoint's 96..400 window.
 */
export function dpiForScale(scale: number): number {
  if (scale > 3) return 400
  if (scale > 1.5) return 300
  return BASE_DPI
}
