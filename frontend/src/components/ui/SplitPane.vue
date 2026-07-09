<script setup lang="ts">
/**
 * SplitPane — a horizontal two-pane split with a resizable divider
 * (CONTRACTS C6 / DECISIONS D8). Modeled on ChatPage's inline divider (which is
 * NOT refactored in v3). The Space page (Session 4) uses it for Materials|Viewer.
 *
 * The persisted value is the LEFT pane's width as a percentage, clamped to
 * [min, max], stored in `localStorage[storageKey]`. Slots `#left` / `#right`.
 * The divider supports mouse, touch and keyboard (Arrow/Home/End) resize and is
 * exposed as an ARIA separator.
 */
import { computed, onBeforeUnmount, ref } from 'vue'

const props = withDefaults(
  defineProps<{
    storageKey: string
    /** Minimum left-pane width (percent). */
    min?: number
    /** Maximum left-pane width (percent). */
    max?: number
    /** Initial left-pane width (percent) when nothing is stored. */
    initial?: number
  }>(),
  {
    min: 25,
    max: 65,
    initial: 42,
  },
)

const containerRef = ref<HTMLElement | null>(null)
const isDragging = ref(false)

function clamp(pct: number): number {
  return Math.max(props.min, Math.min(props.max, pct))
}

function readStored(): number {
  try {
    const raw = localStorage.getItem(props.storageKey)
    const n = raw !== null ? Number(raw) : NaN
    if (Number.isFinite(n)) return clamp(n)
  } catch {
    /* ignore storage failures */
  }
  return clamp(props.initial)
}

const leftPct = ref(readStored())

function persist() {
  try {
    localStorage.setItem(props.storageKey, String(Math.round(leftPct.value)))
  } catch {
    /* ignore storage failures */
  }
}

/** Convert a client X coordinate to a clamped left-pane percentage. */
function pctFromClientX(clientX: number): number {
  const el = containerRef.value
  if (!el) return leftPct.value
  const rect = el.getBoundingClientRect()
  if (rect.width === 0) return leftPct.value
  return clamp(((clientX - rect.left) / rect.width) * 100)
}

// --- Mouse ---
function startDrag(e: MouseEvent) {
  isDragging.value = true
  e.preventDefault()
  document.addEventListener('mousemove', onDrag)
  document.addEventListener('mouseup', stopDrag)
}
function onDrag(e: MouseEvent) {
  if (!isDragging.value) return
  leftPct.value = pctFromClientX(e.clientX)
}
function stopDrag() {
  isDragging.value = false
  document.removeEventListener('mousemove', onDrag)
  document.removeEventListener('mouseup', stopDrag)
  persist()
}

// --- Touch ---
function startTouch() {
  isDragging.value = true
  document.addEventListener('touchmove', onTouch, { passive: false })
  document.addEventListener('touchend', stopTouch)
  document.addEventListener('touchcancel', stopTouch)
}
function onTouch(e: TouchEvent) {
  if (!isDragging.value) return
  const t = e.touches[0]
  if (!t) return
  e.preventDefault()
  leftPct.value = pctFromClientX(t.clientX)
}
function stopTouch() {
  isDragging.value = false
  document.removeEventListener('touchmove', onTouch)
  document.removeEventListener('touchend', stopTouch)
  document.removeEventListener('touchcancel', stopTouch)
  persist()
}

// --- Keyboard (accessibility) ---
function onKey(e: KeyboardEvent) {
  const step = e.shiftKey ? 10 : 4
  if (e.key === 'ArrowLeft') leftPct.value = clamp(leftPct.value - step)
  else if (e.key === 'ArrowRight') leftPct.value = clamp(leftPct.value + step)
  else if (e.key === 'Home') leftPct.value = props.min
  else if (e.key === 'End') leftPct.value = props.max
  else return
  e.preventDefault()
  persist()
}

onBeforeUnmount(() => {
  document.removeEventListener('mousemove', onDrag)
  document.removeEventListener('mouseup', stopDrag)
  document.removeEventListener('touchmove', onTouch)
  document.removeEventListener('touchend', stopTouch)
  document.removeEventListener('touchcancel', stopTouch)
})

const leftStyle = computed(() => ({ width: `${leftPct.value}%` }))
const rightStyle = computed(() => ({ width: `${100 - leftPct.value}%` }))

defineExpose({ leftPct })
</script>

<template>
  <div
    ref="containerRef"
    class="flex w-full items-stretch"
    :class="{ 'cursor-col-resize select-none': isDragging }"
  >
    <div class="min-w-0 overflow-hidden" data-pane="left" :style="leftStyle">
      <slot name="left" />
    </div>

    <!-- Resizable divider (mouse + touch + keyboard). -->
    <div
      class="group relative w-px shrink-0 cursor-col-resize touch-none bg-line"
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize panes"
      :aria-valuenow="Math.round(leftPct)"
      :aria-valuemin="min"
      :aria-valuemax="max"
      tabindex="0"
      @mousedown="startDrag"
      @touchstart="startTouch"
      @keydown="onKey"
    >
      <!-- Widened invisible hit area for easier grabbing. -->
      <span class="absolute inset-y-0 -left-1.5 -right-1.5" aria-hidden="true" />
      <!-- Grip indicator (shows on hover/focus). -->
      <span
        class="absolute left-1/2 top-1/2 h-8 w-1 -translate-x-1/2 -translate-y-1/2 rounded-full bg-line-strong opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100"
        aria-hidden="true"
      />
    </div>

    <div class="min-w-0 overflow-hidden" data-pane="right" :style="rightStyle">
      <slot name="right" />
    </div>
  </div>
</template>
