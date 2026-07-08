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
 */
import { ref, computed, watch, onBeforeUnmount } from 'vue'
import { documentsApi } from '@/api/services'
import { renderStudyMarkdown } from '@/components/study/markdown'
import type { DocumentInfo } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'
import PdfViewerPane from './PdfViewerPane.vue'

const props = defineProps<{
  document: DocumentInfo
  /** 0-based current page (v-model:page) — only meaningful for PDFs. */
  page: number
  /** Disable the PDF ask-page button while a generation is streaming. */
  streaming?: boolean
}>()

const emit = defineEmits<{
  (e: 'update:page', page: number): void
  (e: 'close'): void
  (e: 'ask-page'): void
}>()

const isPdf = computed(() => props.document.file_type === 'pdf')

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
    @update:page="(p) => emit('update:page', p)"
    @close="emit('close')"
    @ask-page="emit('ask-page')"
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
      <div class="flex shrink-0 items-center gap-1 rounded-lg border border-line bg-surface p-0.5">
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

    <div class="scroll-thin flex-1 overflow-auto p-3 sm:p-4">
      <!-- Load error -->
      <div
        v-if="error"
        class="mx-auto flex max-w-3xl flex-col items-center rounded-xl border border-danger/40 bg-danger/10 px-6 py-10 text-center"
      >
        <AppIcon name="alert" class="h-6 w-6 text-danger" />
        <p class="mt-2 text-sm text-danger">{{ error }}</p>
        <button type="button" class="btn-ghost mt-4 px-4 py-2 text-sm" @click="loadContent()">Retry</button>
      </div>

      <!-- Image -->
      <div v-else-if="document.file_type === 'image'" data-testid="image-viewer">
        <img
          v-if="imageUrl"
          :src="imageUrl"
          :alt="document.filename"
          class="mx-auto max-w-full rounded-xl border border-line shadow-elevated"
        />
        <div
          v-else
          class="mx-auto aspect-[3/4] w-full max-w-3xl animate-pulse rounded-xl border border-line bg-surface/60"
        />
      </div>

      <!-- Markdown (rendered) -->
      <div
        v-else-if="document.file_type === 'markdown'"
        data-testid="markdown-viewer"
        class="markdown mx-auto max-w-3xl"
        v-html="renderedHtml"
      />

      <!-- Plain text -->
      <pre
        v-else
        data-testid="text-viewer"
        class="mx-auto max-w-3xl whitespace-pre-wrap break-words rounded-xl border border-line bg-surface/60 p-4 font-mono text-sm text-ink"
      >{{ textContent }}</pre>
    </div>
  </div>
</template>
