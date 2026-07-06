<script setup lang="ts">
import { ref, onMounted, watch, nextTick, computed, onBeforeUnmount } from 'vue'
import { useRoute } from 'vue-router'
import { chatApi, documentsApi } from '@/api/services'
import { ApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { useMaterialsStore } from '@/stores/materials'
import type { DocumentInfo, MessageInfo, SourceReference } from '@/types'
import MarkdownIt from 'markdown-it'
import BrandMark from '@/components/ui/BrandMark.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import MessageBubble from '@/components/chat/MessageBubble.vue'
import ThinkingIndicator from '@/components/chat/ThinkingIndicator.vue'
import SubjectTree, { type SelectionContext } from '@/components/chat/SubjectTree.vue'
import NewSubjectModal from '@/components/home/NewSubjectModal.vue'

const route = useRoute()
const auth = useAuthStore()
const materials = useMaterialsStore()
const md = new MarkdownIt()

// --- Chat context selection (the ONLY thing needed to start chatting) ---
// A subject (folderId null) or a specific folder within a subject.
const selectedContext = ref<SelectionContext | null>(null)

const messages = ref<MessageInfo[]>([])
const inputMessage = ref('')
const sending = ref(false)
const conversationId = ref<number | null>(null)
const messagesContainer = ref<HTMLElement | null>(null)

// PDF viewer state.
// The file/page-image endpoints are auth-protected and cannot be loaded via a
// plain <img src>/<iframe> (those can't send the Authorization header). Instead
// we fetch them as blobs with auth and render via object URLs, revoking the
// previous URL whenever it changes to avoid leaks.
const viewingDocument = ref<DocumentInfo | null>(null)
const viewingPage = ref(0)
const pageImageObjectUrl = ref('')
const pageImageLoading = ref(false)
const pageImageError = ref('')
let pageImageRequestId = 0

/** Id of the document currently open in the viewer (highlights it in the tree). */
const activeDocumentId = computed(() => viewingDocument.value?.id ?? null)

// --- Upload state ---
const fileInput = ref<HTMLInputElement | null>(null)
const uploading = ref(false)
const uploadError = ref('')
const uploadIsGlobal = ref(false)
const uploadNeedsKey = ref(false)
/** Subject + folder the next upload targets (folder null = subject root). */
const uploadTargetSubjectId = ref<number | null>(null)
const uploadTargetFolderId = ref<number | null>(null)

// New-subject modal
const showNewSubject = ref(false)

// === Derived context info (subject + optional folder) ===
const contextSubject = computed(() =>
  selectedContext.value
    ? (materials.subjects.find((s) => s.id === selectedContext.value!.subjectId) ?? null)
    : null,
)
const contextFolder = computed(() => {
  const ctx = selectedContext.value
  if (!ctx || ctx.folderId === null) return null
  const mats = materials.materialsFor(ctx.subjectId)
  return mats.folders.find((f) => f.id === ctx.folderId) ?? null
})
/** True once a context has been picked (subject or folder). */
const hasContext = computed(() => selectedContext.value !== null)
/** Input is usable when a context is picked OR a document is open (ask-page). */
const canChat = computed(() => hasContext.value || viewingDocument.value !== null)

// Load the user's subjects on mount (the tree lazy-loads each subject's
// materials on expand). If a /chat/:subjectSlug was given, preselect & expand it.
onMounted(async () => {
  try {
    await materials.loadSubjects()
  } catch (e) {
    console.error('Failed to load subjects:', e)
    return
  }
  const slug = route.params.subjectSlug as string | undefined
  if (slug) {
    const match = materials.subjects.find((s) => s.slug === slug)
    if (match) {
      selectedContext.value = { subjectId: match.id, folderId: null }
      // Warm the cache so contextFolder/citation lookups work immediately.
      materials.ensureMaterials(match.id)
    }
  }
})

// Reset the conversation whenever the selected context changes (subject OR
// folder). Mirrors the old "switching subject clears the chat" behaviour.
watch(
  selectedContext,
  (ctx, prev) => {
    const changed =
      (ctx?.subjectId ?? null) !== (prev?.subjectId ?? null) ||
      (ctx?.folderId ?? null) !== (prev?.folderId ?? null)
    if (!changed) return
    messages.value = []
    conversationId.value = null
    // Make sure the newly-selected subject's materials are loaded (for citation
    // resolution + the folder label).
    if (ctx) materials.ensureMaterials(ctx.subjectId)
  },
  { deep: true },
)

// ============================================================
// Resizable panel
// ============================================================
const panelWidth = ref(40) // percentage for right panel
const isDragging = ref(false)
const containerRef = ref<HTMLElement | null>(null)

function startDrag(e: MouseEvent) {
  isDragging.value = true
  e.preventDefault()
  document.addEventListener('mousemove', onDrag)
  document.addEventListener('mouseup', stopDrag)
}
function onDrag(e: MouseEvent) {
  if (!isDragging.value || !containerRef.value) return
  const rect = containerRef.value.getBoundingClientRect()
  const x = e.clientX - rect.left
  const pct = ((rect.width - x) / rect.width) * 100
  panelWidth.value = Math.max(20, Math.min(60, pct))
}
function stopDrag() {
  isDragging.value = false
  document.removeEventListener('mousemove', onDrag)
  document.removeEventListener('mouseup', stopDrag)
}

const chatWidth = computed(() => `${100 - panelWidth.value}%`)
const sourceWidth = computed(() => `${panelWidth.value}%`)

// ============================================================
// Context selection + document open (from <SubjectTree>)
// ============================================================
function onSelectContext(ctx: SelectionContext) {
  selectedContext.value = ctx
}

function onTreeOpenDocument(payload: { subjectId: number; doc: DocumentInfo }) {
  openDocument(payload.doc)
}

// ============================================================
// Upload (delegated up from the tree; ChatPage owns the key banner)
// ============================================================
function onUploadInto(payload: { subjectId: number; folderId: number | null }) {
  uploadError.value = ''
  uploadNeedsKey.value = false
  uploadTargetSubjectId.value = payload.subjectId
  uploadTargetFolderId.value = payload.folderId
  fileInput.value?.click()
}

async function onFileSelected(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  // Reset the input so selecting the same file again re-triggers change.
  input.value = ''
  const subjectId = uploadTargetSubjectId.value
  if (!file || subjectId === null || uploading.value) return

  if (!file.name.toLowerCase().endsWith('.pdf')) {
    uploadError.value = 'Please choose a PDF file.'
    return
  }

  uploading.value = true
  uploadError.value = ''
  uploadNeedsKey.value = false
  try {
    await materials.uploadDocument(subjectId, file, uploadIsGlobal.value, uploadTargetFolderId.value)
  } catch (err) {
    if (err instanceof ApiError && err.status === 403) {
      // Backend signals a missing Gemini key on 403 for upload/chat.
      uploadNeedsKey.value = true
    } else {
      uploadError.value = err instanceof Error ? err.message : 'Upload failed.'
    }
  } finally {
    uploading.value = false
    uploadTargetSubjectId.value = null
    uploadTargetFolderId.value = null
  }
}

// ============================================================
// New subject
// ============================================================
async function onNewSubjectCreated(subjectId: number) {
  showNewSubject.value = false
  // Re-fetch the list so the new subject reliably appears, then select it.
  try {
    await materials.loadSubjects()
  } catch (e) {
    console.error('Failed to refresh subjects after create:', e)
  }
  if (materials.subjects.some((s) => s.id === subjectId)) {
    selectedContext.value = { subjectId, folderId: null }
    materials.ensureMaterials(subjectId)
  }
}

// ============================================================
// Chat
// ============================================================
async function sendMessage() {
  const ctx = selectedContext.value
  if (!inputMessage.value.trim() || !ctx || sending.value) return

  const userMsg: MessageInfo = {
    id: Date.now(),
    role: 'user',
    content: inputMessage.value,
    created_at: new Date().toISOString(),
  }
  messages.value.push(userMsg)
  const question = inputMessage.value
  inputMessage.value = ''
  sending.value = true

  await scrollToBottom()

  try {
    const response = await chatApi.send({
      message: question,
      subject_id: ctx.subjectId,
      folder_id: ctx.folderId,
      conversation_id: conversationId.value,
    })

    conversationId.value = response.conversation_id

    messages.value.push({
      id: Date.now() + 1,
      role: 'assistant',
      content: response.message,
      sources: response.sources,
      created_at: new Date().toISOString(),
    })
  } catch (e: unknown) {
    const errMsg = e instanceof Error ? e.message : 'Failed to get response'
    messages.value.push({
      id: Date.now() + 1,
      role: 'assistant',
      content: `Error: ${errMsg}`,
      created_at: new Date().toISOString(),
    })
  } finally {
    sending.value = false
    await scrollToBottom()
  }
}

// Ask about the page currently open in the viewer (document-scoped; works even
// without a selected context).
async function askAboutPage() {
  if (!viewingDocument.value || !inputMessage.value.trim() || sending.value) return

  const userMsg: MessageInfo = {
    id: Date.now(),
    role: 'user',
    content: `[Page ${viewingPage.value + 1} of ${viewingDocument.value.filename}] ${inputMessage.value}`,
    created_at: new Date().toISOString(),
  }
  messages.value.push(userMsg)
  const question = inputMessage.value
  inputMessage.value = ''
  sending.value = true

  await scrollToBottom()

  try {
    const response = await chatApi.sendPageQuestion({
      message: question,
      document_id: viewingDocument.value.id,
      page_number: viewingPage.value,
      conversation_id: conversationId.value,
    })

    conversationId.value = response.conversation_id
    messages.value.push({
      id: Date.now() + 1,
      role: 'assistant',
      content: response.message,
      sources: response.sources,
      created_at: new Date().toISOString(),
    })
  } catch (e: unknown) {
    const errMsg = e instanceof Error ? e.message : 'Failed to get response'
    messages.value.push({
      id: Date.now() + 1,
      role: 'assistant',
      content: `Error: ${errMsg}`,
      created_at: new Date().toISOString(),
    })
  } finally {
    sending.value = false
    await scrollToBottom()
  }
}

// ============================================================
// PDF viewer
// ============================================================
function openDocument(doc: DocumentInfo, page = 0) {
  viewingDocument.value = doc
  viewingPage.value = page
}

// Resolve a citation against the cached documents of the source's subject. We
// look up by the source's document_id across the active context's subject AND
// the document currently open (covers cross-subject globals).
function onCitationClick(source: SourceReference) {
  const candidates: DocumentInfo[] = []
  if (selectedContext.value) {
    candidates.push(...materials.materialsFor(selectedContext.value.subjectId).documents)
  }
  if (viewingDocument.value) {
    candidates.push(...materials.materialsFor(viewingDocument.value.subject_id).documents)
  }
  const doc = candidates.find((d) => d.id === source.document_id)
  if (doc) openDocument(doc, source.page_number)
}

function prevPage() {
  if (viewingPage.value > 0) viewingPage.value--
}
function nextPage() {
  if (viewingDocument.value && viewingPage.value < viewingDocument.value.total_pages - 1) {
    viewingPage.value++
  }
}
function closeViewer() {
  viewingDocument.value = null
}

// Render markdown with citation links
function renderMessage(content: string, sources?: SourceReference[] | null): string {
  let rendered = md.render(content)
  if (sources && sources.length > 0) {
    rendered = rendered.replace(/\[(\d+)]/g, (match, num) => {
      const idx = parseInt(num) - 1
      const src = idx >= 0 && idx < sources.length ? sources[idx] : undefined
      if (src) {
        return `<button class="citation-btn" data-source-idx="${idx}" title="${src.filename}, p.${src.page_number + 1}">[${num}]</button>`
      }
      return match
    })
  }
  return rendered
}

async function scrollToBottom() {
  await nextTick()
  if (messagesContainer.value) {
    messagesContainer.value.scrollTop = messagesContainer.value.scrollHeight
  }
}

/** Revoke the current page-image object URL (if any) and clear it. */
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
  const doc = viewingDocument.value
  if (!doc) {
    revokePageImage()
    return
  }
  const requestId = ++pageImageRequestId
  pageImageLoading.value = true
  pageImageError.value = ''
  try {
    const objectUrl = await documentsApi.getPageImageObjectUrl(doc.id, viewingPage.value)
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
watch([viewingDocument, viewingPage], () => {
  loadPageImage()
})

onBeforeUnmount(() => {
  revokePageImage()
  document.removeEventListener('mousemove', onDrag)
  document.removeEventListener('mouseup', stopDrag)
})
</script>

<template>
  <div class="flex h-screen flex-col text-ink">
    <!-- ===================== Top bar ===================== -->
    <header
      class="z-20 flex shrink-0 items-center gap-3 border-b border-line bg-canvas-soft/80 px-4 py-2.5 backdrop-blur-xl sm:gap-4"
    >
      <RouterLink
        to="/"
        class="shrink-0 rounded-lg transition-opacity hover:opacity-90 focus-visible:opacity-90"
        aria-label="PaperMind home"
      >
        <BrandMark size="sm" />
      </RouterLink>

      <span class="h-6 w-px bg-line" aria-hidden="true" />

      <!-- Active context (Subject or Subject › Folder) -->
      <div class="flex min-w-0 flex-1 items-center gap-2">
        <template v-if="contextSubject">
          <span
            class="inline-flex min-w-0 items-center gap-1.5 rounded-xl border border-accent/30 bg-accent/10 px-3 py-1.5 text-sm"
          >
            <AppIcon
              :name="contextFolder ? 'folder-open' : 'book'"
              class="h-4 w-4 shrink-0 text-accent-soft"
            />
            <span class="min-w-0 truncate font-medium text-ink">
              {{ contextSubject.name }}
            </span>
            <template v-if="contextFolder">
              <AppIcon name="chevron-right" class="h-3.5 w-3.5 shrink-0 text-ink-muted" />
              <span class="min-w-0 truncate text-ink-soft">{{ contextFolder.name }}</span>
            </template>
          </span>
        </template>
        <span v-else class="text-sm text-ink-muted">
          No context selected
        </span>
      </div>
    </header>

    <!-- ============ Main two-panel resizable layout ============ -->
    <div
      ref="containerRef"
      class="flex flex-1 overflow-hidden"
      :class="{ 'cursor-col-resize select-none': isDragging }"
    >
      <!-- ---------------- Left: Chat ---------------- -->
      <div class="flex flex-col" :style="{ width: chatWidth }">
        <!-- Messages -->
        <div
          ref="messagesContainer"
          class="scroll-thin flex-1 space-y-5 overflow-y-auto px-4 py-6 sm:px-6"
        >
          <!-- No context selected -->
          <div
            v-if="!hasContext && !viewingDocument"
            class="flex h-full flex-col items-center justify-center text-center"
          >
            <span
              class="grid h-16 w-16 place-items-center rounded-2xl border border-line bg-surface text-accent shadow-soft"
            >
              <AppIcon name="layers" class="h-8 w-8" />
            </span>
            <h2 class="mt-5 text-lg font-semibold text-ink">Select a subject or folder to start</h2>
            <p class="mt-2 max-w-xs text-sm text-ink-muted">
              Pick a subject or folder on the right to start chatting.
            </p>
          </div>

          <!-- Context selected, no messages -->
          <div
            v-else-if="messages.length === 0"
            class="flex h-full flex-col items-center justify-center text-center"
          >
            <span
              class="grid h-16 w-16 place-items-center rounded-2xl accent-gradient text-white shadow-glow ring-1 ring-white/10"
            >
              <AppIcon name="sparkles" class="h-8 w-8" />
            </span>
            <h2 class="mt-5 text-lg font-semibold text-ink">
              <template v-if="contextFolder">Ask about {{ contextFolder.name }}</template>
              <template v-else-if="contextSubject">Ask about {{ contextSubject.name }}</template>
              <template v-else>Ask about this document</template>
            </h2>
            <p class="mt-2 max-w-sm text-sm text-ink-muted">
              PaperMind searches the selected materials and answers with citations you can open.
            </p>
          </div>

          <!-- Conversation -->
          <template v-else>
            <MessageBubble
              v-for="msg in messages"
              :key="msg.id"
              :message="msg"
              :rendered-html="
                msg.role === 'assistant' ? renderMessage(msg.content, msg.sources) : undefined
              "
              @cite="onCitationClick"
            />
          </template>

          <ThinkingIndicator v-if="sending" class="animate-fade-up" />
        </div>

        <!-- Input area -->
        <div class="shrink-0 border-t border-line bg-canvas-soft/60 px-4 py-3.5 sm:px-6">
          <!-- Page-context chip -->
          <div
            v-if="viewingDocument"
            class="mb-2.5 flex items-center gap-2 rounded-xl border border-accent/30 bg-accent/10 px-3 py-1.5 text-xs"
          >
            <AppIcon name="pin" class="h-3.5 w-3.5 shrink-0 text-accent-soft" />
            <span class="min-w-0 flex-1 truncate text-ink-soft">
              Asking about <span class="font-medium text-ink">{{ viewingDocument.filename }}</span>
              · page {{ viewingPage + 1 }}
            </span>
            <button
              type="button"
              class="shrink-0 font-medium text-accent-soft transition-colors hover:text-accent-ink"
              @click="closeViewer()"
            >
              Clear
            </button>
          </div>

          <form
            class="flex items-end gap-2.5"
            @submit.prevent="viewingDocument ? askAboutPage() : sendMessage()"
          >
            <div class="relative flex-1">
              <input
                v-model="inputMessage"
                :placeholder="
                  viewingDocument
                    ? `Ask about page ${viewingPage + 1}…`
                    : hasContext
                      ? 'Ask a question about the selected materials…'
                      : 'Select a subject or folder on the right to start chatting.'
                "
                :disabled="!canChat || sending"
                class="w-full rounded-xl2 border border-line bg-surface-soft px-4 py-3 text-sm text-ink shadow-soft transition-colors placeholder:text-ink-faint hover:border-line-strong focus:border-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
              />
            </div>
            <button
              type="submit"
              :disabled="!canChat || !inputMessage.trim() || sending"
              class="btn-primary h-[2.875rem] w-[2.875rem] shrink-0 !rounded-xl2 p-0"
              aria-label="Send message"
            >
              <AppIcon name="send" class="h-5 w-5" />
            </button>
          </form>
        </div>
      </div>

      <!-- ---------------- Resizable divider ---------------- -->
      <div
        class="group relative w-px shrink-0 cursor-col-resize bg-line"
        role="separator"
        aria-orientation="vertical"
        @mousedown="startDrag"
      >
        <span
          class="absolute inset-y-0 -left-1.5 -right-1.5 transition-colors"
          :class="isDragging ? '' : 'group-hover:bg-accent/20'"
        />
        <span
          class="absolute inset-y-0 left-0 w-px transition-colors"
          :class="isDragging ? 'bg-accent' : 'group-hover:bg-accent/60'"
        />
      </div>

      <!-- ---------------- Right: Source panel ---------------- -->
      <div class="flex flex-col bg-canvas-soft/40" :style="{ width: sourceWidth }">
        <!-- Hidden file input shared by all upload entry points -->
        <input
          ref="fileInput"
          type="file"
          accept="application/pdf,.pdf"
          class="hidden"
          @change="onFileSelected"
        />

        <!-- PDF Viewer -->
        <template v-if="viewingDocument">
          <div
            class="flex shrink-0 items-center justify-between gap-2 border-b border-line bg-canvas-soft/70 px-3 py-2.5 backdrop-blur-xl"
          >
            <button
              type="button"
              class="inline-flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-sm text-ink-soft transition-colors hover:bg-surface-soft hover:text-ink"
              @click="closeViewer()"
            >
              <AppIcon name="arrow-left" class="h-4 w-4" />
              <span class="hidden sm:inline">Materials</span>
            </button>
            <span class="mx-1 min-w-0 flex-1 truncate text-center text-sm font-medium text-ink">
              {{ viewingDocument.filename }}
            </span>
            <div
              class="flex shrink-0 items-center gap-1 rounded-lg border border-line bg-surface p-0.5"
            >
              <button
                type="button"
                class="grid h-7 w-7 place-items-center rounded-md text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink disabled:opacity-30 disabled:hover:bg-transparent"
                :disabled="viewingPage <= 0"
                aria-label="Previous page"
                @click="prevPage()"
              >
                <AppIcon name="chevron-left" class="h-4 w-4" />
              </button>
              <span class="px-1 font-mono text-xs text-ink-muted">
                {{ viewingPage + 1 }} / {{ viewingDocument.total_pages }}
              </span>
              <button
                type="button"
                class="grid h-7 w-7 place-items-center rounded-md text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink disabled:opacity-30 disabled:hover:bg-transparent"
                :disabled="viewingPage >= viewingDocument.total_pages - 1"
                aria-label="Next page"
                @click="nextPage()"
              >
                <AppIcon name="chevron-right" class="h-4 w-4" />
              </button>
            </div>
          </div>

          <div class="scroll-thin flex-1 overflow-auto p-3 sm:p-4">
            <!-- Error loading the page image -->
            <div
              v-if="pageImageError"
              class="mx-auto flex max-w-3xl flex-col items-center rounded-xl border border-danger/40 bg-danger/10 px-6 py-10 text-center"
            >
              <AppIcon name="alert" class="h-6 w-6 text-danger" />
              <p class="mt-2 text-sm text-danger">{{ pageImageError }}</p>
              <button
                type="button"
                class="btn-ghost mt-4 px-4 py-2 text-sm"
                @click="loadPageImage()"
              >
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
              :alt="`Page ${viewingPage + 1} of ${viewingDocument.filename}`"
              class="mx-auto w-full max-w-3xl rounded-xl border border-line shadow-elevated transition-opacity"
              :class="pageImageLoading ? 'opacity-60' : 'opacity-100'"
            />
          </div>

          <div class="shrink-0 border-t border-line bg-canvas-soft/60 px-3 py-2.5">
            <button type="button" class="btn-ghost w-full py-2.5 text-sm" @click="inputMessage = ''">
              <AppIcon name="chat" class="h-4 w-4" />
              Ask about this page
            </button>
          </div>
        </template>

        <!-- ============ Multi-subject materials tree ============ -->
        <template v-else>
          <!-- is_global upload toggle + status -->
          <div class="shrink-0 border-b border-line bg-canvas-soft/40 px-3 py-2.5">
            <label class="flex cursor-pointer items-center gap-2 text-xs text-ink-muted">
              <input v-model="uploadIsGlobal" type="checkbox" :disabled="uploading" class="sr-only" />
              <span
                class="grid h-4 w-4 shrink-0 place-items-center rounded border transition-colors"
                :class="
                  uploadIsGlobal ? 'border-accent accent-gradient text-white' : 'border-line bg-surface'
                "
              >
                <AppIcon v-if="uploadIsGlobal" name="check" class="h-3 w-3" />
              </span>
              <span class="inline-flex items-center gap-1">
                <AppIcon name="globe" class="h-3.5 w-3.5" />
                New uploads visible to everyone
              </span>
            </label>

            <!-- Proactive hint: no Gemini key yet, so uploads will fail. -->
            <div
              v-if="!auth.hasGeminiKey && !uploadNeedsKey"
              class="mt-2 flex items-center gap-1.5 text-xs text-ink-muted"
            >
              <AppIcon name="key" class="h-3.5 w-3.5 shrink-0 text-accent-soft" />
              <span class="min-w-0 flex-1">
                A Gemini API key is needed to upload.
                <RouterLink
                  to="/profile"
                  class="font-medium text-accent-soft underline underline-offset-2 hover:text-accent-ink"
                >
                  Add yours
                </RouterLink>
              </span>
            </div>

            <p v-if="uploading" class="mt-2 flex items-center gap-1.5 text-xs text-ink-muted">
              <AppIcon name="spinner" class="h-3.5 w-3.5 animate-spin text-accent-soft" />
              Uploading &amp; processing — this can take a minute. Keep this tab open.
            </p>

            <!-- Missing Gemini key (403): prominent, actionable banner. -->
            <div
              v-if="uploadNeedsKey"
              class="mt-2.5 rounded-lg border border-accent/50 bg-accent/10 px-3 py-2.5 text-xs text-accent-ink"
            >
              <div class="flex items-start gap-2">
                <AppIcon name="key" class="mt-0.5 h-4 w-4 shrink-0" />
                <div class="min-w-0 flex-1">
                  <p class="font-semibold text-ink">Gemini API key required</p>
                  <p class="mt-0.5 text-accent-ink/90">
                    Uploading and processing PDFs needs a Gemini API key on your profile.
                  </p>
                </div>
              </div>
              <RouterLink
                to="/profile"
                class="btn-primary mt-2.5 w-full justify-center px-3 py-2 text-xs"
              >
                <AppIcon name="key" class="h-3.5 w-3.5" />
                Add your Gemini key
              </RouterLink>
            </div>

            <!-- Upload error -->
            <div
              v-else-if="uploadError"
              class="mt-2.5 flex items-start gap-2 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-xs text-danger"
            >
              <AppIcon name="alert" class="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span class="min-w-0 flex-1">{{ uploadError }}</span>
            </div>
          </div>

          <!-- The multi-subject tree -->
          <SubjectTree
            :selected="selectedContext"
            :active-document-id="activeDocumentId"
            class="flex-1 overflow-hidden"
            @select-context="onSelectContext"
            @open-document="onTreeOpenDocument"
            @new-subject="showNewSubject = true"
            @upload-into="onUploadInto"
          />
        </template>
      </div>
    </div>

    <!-- New subject modal -->
    <NewSubjectModal
      v-if="showNewSubject"
      @close="showNewSubject = false"
      @created="(subject) => onNewSubjectCreated(subject.id)"
    />
  </div>
</template>
