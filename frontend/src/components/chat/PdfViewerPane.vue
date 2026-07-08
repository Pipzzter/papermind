<script setup lang="ts">
/**
 * PDF page viewer pane (extracted verbatim from the old ChatPage).
 *
 * The file/page-image endpoints are auth-protected and cannot be loaded via a
 * plain <img src> (which can't send the Authorization header), so pages are
 * fetched as authenticated blobs and rendered via object URLs. Kept intact from
 * the original: the request-id staleness guard (ignore late responses when the
 * user pages quickly), object-URL revocation on change/unmount, and the
 * error + retry affordance.
 *
 * The "Ask about this page" button (previously dead — it just cleared the
 * input) now emits `ask-page`; the parent sends the composer text to the page
 * chat endpoint. It's disabled while no page is loaded or a stream is running.
 */
import { ref, computed, watch, onBeforeUnmount } from 'vue'
import { documentsApi } from '@/api/services'
import type { DocumentInfo } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'

const props = defineProps<{
  document: DocumentInfo
  /** 0-based current page (v-model:page). */
  page: number
  /** Disable the ask-page button while a generation is streaming. */
  streaming?: boolean
}>()

const emit = defineEmits<{
  (e: 'update:page', page: number): void
  (e: 'close'): void
  (e: 'ask-page'): void
}>()

const pageImageObjectUrl = ref('')
const pageImageLoading = ref(false)
const pageImageError = ref('')
let pageImageRequestId = 0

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

/**
 * Fetch the currently-viewed page image as an authenticated blob and expose it
 * as an object URL. Uses a request id to ignore stale responses if the user
 * pages quickly. Revokes the previous URL on each successful load.
 */
async function loadPageImage() {
  const doc = props.document
  const requestId = ++pageImageRequestId
  pageImageLoading.value = true
  pageImageError.value = ''
  try {
    const objectUrl = await documentsApi.getPageImageObjectUrl(doc.id, props.page)
    if (requestId !== pageImageRequestId) {
      // A newer request superseded this one; discard.
      URL.revokeObjectURL(objectUrl)
      return
    }
    revokePageImage()
    pageImageObjectUrl.value = objectUrl
  } catch (e) {
    if (requestId !== pageImageRequestId) return
    pageImageError.value = e instanceof Error ? e.message : 'Failed to load page.'
  } finally {
    if (requestId === pageImageRequestId) pageImageLoading.value = false
  }
}

// Reload the page image whenever the document or page changes.
watch(
  () => [props.document.id, props.page] as const,
  () => loadPageImage(),
  { immediate: true },
)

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
  revokePageImage()
})
</script>

<template>
  <div class="flex h-full flex-col">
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
            <AppIcon :name="pdfActionLoading ? 'spinner' : 'external'" class="h-4 w-4" :class="pdfActionLoading ? 'animate-spin' : ''" />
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
      </div>
    </div>

    <!-- Full-PDF action error (fetching the blob failed) -->
    <div
      v-if="pdfActionError"
      class="flex items-center gap-2 border-b border-danger/30 bg-danger/10 px-3 py-1.5 text-xs text-danger"
    >
      <AppIcon name="alert" class="h-3.5 w-3.5 shrink-0" />
      <span class="min-w-0 flex-1">{{ pdfActionError }}</span>
      <button type="button" class="shrink-0 font-medium underline underline-offset-2" @click="pdfActionError = ''">
        Dismiss
      </button>
    </div>

    <div class="scroll-thin flex-1 overflow-auto p-3 sm:p-4">
      <!-- Error loading the page image -->
      <div
        v-if="pageImageError"
        class="mx-auto flex max-w-3xl flex-col items-center rounded-xl border border-danger/40 bg-danger/10 px-6 py-10 text-center"
      >
        <AppIcon name="alert" class="h-6 w-6 text-danger" />
        <p class="mt-2 text-sm text-danger">{{ pageImageError }}</p>
        <button type="button" class="btn-ghost mt-4 px-4 py-2 text-sm" @click="loadPageImage()">
          Retry
        </button>
      </div>

      <!-- Loading skeleton -->
      <div
        v-else-if="pageImageLoading && !pageImageObjectUrl"
        class="mx-auto aspect-[3/4] w-full max-w-3xl animate-pulse rounded-xl border border-line bg-surface/60"
      />

      <!-- Page image (authenticated object URL) -->
      <img
        v-else-if="pageImageObjectUrl"
        :src="pageImageObjectUrl"
        :alt="`Page ${page + 1} of ${document.filename}`"
        class="mx-auto w-full max-w-3xl rounded-xl border border-line shadow-elevated transition-opacity"
        :class="pageImageLoading ? 'opacity-60' : 'opacity-100'"
      />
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
