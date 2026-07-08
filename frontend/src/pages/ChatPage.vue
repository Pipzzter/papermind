<script setup lang="ts">
/**
 * ChatPage — orchestrator for the study-chat experience.
 *
 * This used to be a ~700-line monolith holding the chat pane, PDF viewer, upload
 * UI, subject tree and resizable divider inline. It has been split into focused
 * components, with the chat *state* moved into a Pinia store (`useChatStore`) so
 * it survives refreshes / subject switches:
 *
 *   ChatPage.vue            – layout, context selection, upload, divider (here)
 *   ├─ ChatPanel.vue        – messages + streaming assistant bubble + composer
 *   ├─ ConversationHistory  – per-subject chat list (new/open/rename/delete)
 *   ├─ PdfViewerPane.vue    – authenticated page-image viewer (+ ask-page)
 *   └─ SubjectTree.vue      – materials tree (unchanged; upload delegated here)
 *
 * The upload UI + is_global toggle + Gemini-key banner are kept functionally
 * unchanged (Session 5 rebuilds them against Session 3's new API).
 */
import { ref, onMounted, onUnmounted, watch, computed } from 'vue'
import { useRoute } from 'vue-router'
import { ApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { useMaterialsStore } from '@/stores/materials'
import { useChatStore } from '@/stores/chat'
import type { DocumentInfo, SourceReference } from '@/types'
import BrandMark from '@/components/ui/BrandMark.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import SubjectTree, { type SelectionContext } from '@/components/chat/SubjectTree.vue'
import ConversationHistory from '@/components/chat/ConversationHistory.vue'
import ChatPanel from '@/components/chat/ChatPanel.vue'
import PdfViewerPane from '@/components/chat/PdfViewerPane.vue'
import NewSubjectModal from '@/components/home/NewSubjectModal.vue'

const route = useRoute()
const auth = useAuthStore()
const materials = useMaterialsStore()
const chat = useChatStore()

// --- Chat context selection (the ONLY thing needed to start chatting) ---
// A subject (folderId null) or a specific folder within a subject.
const selectedContext = ref<SelectionContext | null>(null)

// PDF viewer state (document + 0-based page). The pane itself owns the
// authenticated page-image fetching; ChatPage only tracks what's open.
const viewingDocument = ref<DocumentInfo | null>(null)
const viewingPage = ref(0)

/** Id of the document currently open in the viewer (highlights it in the tree). */
const activeDocumentId = computed(() => viewingDocument.value?.id ?? null)

// --- Upload state (kept verbatim from the old ChatPage) ---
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

// Chat panel ref (to scroll on citation jump / page ask).
const chatPanelRef = ref<InstanceType<typeof ChatPanel> | null>(null)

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
/** Empty-state heading label for the chat panel. */
const contextLabel = computed(
  () => contextFolder.value?.name ?? contextSubject.value?.name ?? null,
)
/** Page context passed to the composer for "ask about this page" mode. */
const pageContext = computed(() =>
  viewingDocument.value
    ? { filename: viewingDocument.value.filename, page: viewingPage.value }
    : null,
)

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

// Stop every ingestion-status poll when leaving the chat page so timers don't
// leak (the store keeps them running while docs ingest; the view owns teardown).
onUnmounted(() => {
  materials.stopAllPolling()
})

// When the selected subject changes, load its conversation history and restore
// the last-open conversation from localStorage (fixes "refresh wipes the chat").
// A folder change (same subject) does NOT wipe the conversation — folder only
// scopes retrieval for the NEXT message.
watch(
  () => selectedContext.value?.subjectId ?? null,
  async (subjectId, prevSubjectId) => {
    if (subjectId === prevSubjectId) return
    if (subjectId === null) {
      chat.reset()
      return
    }
    materials.ensureMaterials(subjectId)
    // Load the history list, then restore the last conversation (best-effort).
    chat.loadConversations(subjectId).catch(() => {})
    await chat.restoreLastConversation(subjectId)
  },
  { immediate: true },
)

// ============================================================
// Resizable panel — width (percentage for the right panel) persists to
// localStorage so it survives refreshes; supports mouse AND touch dragging.
// ============================================================
const PANEL_WIDTH_KEY = 'papermind_chat_panel_width'
const MIN_PANEL = 20
const MAX_PANEL = 60

function readPanelWidth(): number {
  try {
    const raw = localStorage.getItem(PANEL_WIDTH_KEY)
    const n = raw !== null ? Number(raw) : NaN
    if (Number.isFinite(n)) return Math.max(MIN_PANEL, Math.min(MAX_PANEL, n))
  } catch {
    /* ignore storage failures */
  }
  return 40
}

const panelWidth = ref(readPanelWidth())
const isDragging = ref(false)
const containerRef = ref<HTMLElement | null>(null)

/** Convert a client X coordinate to a clamped right-panel percentage. */
function widthFromClientX(clientX: number): number {
  if (!containerRef.value) return panelWidth.value
  const rect = containerRef.value.getBoundingClientRect()
  const x = clientX - rect.left
  const pct = ((rect.width - x) / rect.width) * 100
  return Math.max(MIN_PANEL, Math.min(MAX_PANEL, pct))
}

function persistPanelWidth() {
  try {
    localStorage.setItem(PANEL_WIDTH_KEY, String(Math.round(panelWidth.value)))
  } catch {
    /* ignore storage failures */
  }
}

// --- Mouse dragging ---
function startDrag(e: MouseEvent) {
  isDragging.value = true
  e.preventDefault()
  document.addEventListener('mousemove', onDrag)
  document.addEventListener('mouseup', stopDrag)
}
function onDrag(e: MouseEvent) {
  if (!isDragging.value) return
  panelWidth.value = widthFromClientX(e.clientX)
}
function stopDrag() {
  isDragging.value = false
  document.removeEventListener('mousemove', onDrag)
  document.removeEventListener('mouseup', stopDrag)
  persistPanelWidth()
}

// --- Touch dragging (cheap parity with mouse) ---
function startTouchDrag() {
  isDragging.value = true
  document.addEventListener('touchmove', onTouchDrag, { passive: false })
  document.addEventListener('touchend', stopTouchDrag)
  document.addEventListener('touchcancel', stopTouchDrag)
}
function onTouchDrag(e: TouchEvent) {
  if (!isDragging.value) return
  const touch = e.touches[0]
  if (!touch) return
  e.preventDefault() // stop the page scrolling while dragging the divider
  panelWidth.value = widthFromClientX(touch.clientX)
}
function stopTouchDrag() {
  isDragging.value = false
  document.removeEventListener('touchmove', onTouchDrag)
  document.removeEventListener('touchend', stopTouchDrag)
  document.removeEventListener('touchcancel', stopTouchDrag)
  persistPanelWidth()
}

// Keyboard resize on the separator (accessibility): arrows nudge the width.
function onDividerKey(e: KeyboardEvent) {
  const step = e.shiftKey ? 10 : 4
  if (e.key === 'ArrowLeft') {
    panelWidth.value = Math.min(MAX_PANEL, panelWidth.value + step)
  } else if (e.key === 'ArrowRight') {
    panelWidth.value = Math.max(MIN_PANEL, panelWidth.value - step)
  } else {
    return
  }
  e.preventDefault()
  persistPanelWidth()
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

/** Progress label while a batch of uploads is in flight (e.g. "Uploading 2/3…"). */
const uploadProgress = ref('')

async function onFileSelected(e: Event) {
  const input = e.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  // Reset the input so selecting the same file again re-triggers change.
  input.value = ''
  const subjectId = uploadTargetSubjectId.value
  const folderId = uploadTargetFolderId.value
  if (files.length === 0 || subjectId === null || uploading.value) return

  // Split PDFs from anything else up front; only PDFs are uploaded.
  const pdfs = files.filter((f) => f.name.toLowerCase().endsWith('.pdf'))
  const skipped = files.length - pdfs.length
  if (pdfs.length === 0) {
    uploadError.value =
      files.length === 1 ? 'Please choose a PDF file.' : 'None of the selected files are PDFs.'
    uploadTargetSubjectId.value = null
    uploadTargetFolderId.value = null
    return
  }

  uploading.value = true
  uploadError.value = ''
  uploadNeedsKey.value = false
  const failures: string[] = []
  try {
    // Sequential uploads: each returns a `pending` document that's tracked
    // independently via the store's status polling.
    for (let i = 0; i < pdfs.length; i++) {
      uploadProgress.value = pdfs.length > 1 ? `Uploading ${i + 1}/${pdfs.length}…` : 'Uploading…'
      try {
        await materials.uploadDocument(subjectId, pdfs[i]!, uploadIsGlobal.value, folderId)
      } catch (err) {
        if (err instanceof ApiError && err.status === 403) {
          // Missing Gemini key: stop the batch — the rest would fail identically.
          uploadNeedsKey.value = true
          break
        }
        failures.push(`${pdfs[i]!.name}: ${err instanceof Error ? err.message : 'upload failed'}`)
      }
    }
    if (failures.length > 0) {
      uploadError.value =
        failures.length === 1
          ? failures[0]!
          : `${failures.length} uploads failed:\n${failures.join('\n')}`
    } else if (skipped > 0) {
      uploadError.value = `Skipped ${skipped} non-PDF file${skipped === 1 ? '' : 's'}.`
    }
  } finally {
    uploading.value = false
    uploadProgress.value = ''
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
// Chat (streaming through the store)
// ============================================================
async function onSend(message: string) {
  const ctx = selectedContext.value
  if (!ctx) return
  try {
    await chat.sendMessage({
      message,
      subjectId: ctx.subjectId,
      folderId: ctx.folderId,
    })
  } catch (e) {
    // 403 (no key) is handled via chat.needsKey banner; log anything else.
    if (!(e instanceof ApiError && e.status === 403)) {
      console.error('Chat failed:', e)
    }
  }
}

async function onAskPage(message: string) {
  const doc = viewingDocument.value
  if (!doc) return
  const displayContent = `[Page ${viewingPage.value + 1} of ${doc.filename}] ${message}`
  try {
    await chat.sendPageQuestion({
      message,
      subjectId: doc.subject_id,
      documentId: doc.id,
      pageNumber: viewingPage.value,
      displayContent,
    })
  } catch (e) {
    if (!(e instanceof ApiError && e.status === 403)) {
      console.error('Page chat failed:', e)
    }
  }
}

// ============================================================
// PDF viewer + citations
// ============================================================
function openDocument(doc: DocumentInfo, page = 0) {
  viewingDocument.value = doc
  viewingPage.value = page
}

function closeViewer() {
  viewingDocument.value = null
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
  if (doc) {
    openDocument(doc, source.page_number)
    chatPanelRef.value?.scrollToBottom()
  }
}

// ============================================================
// Conversation history events
// ============================================================
function onHistoryOpen() {
  chatPanelRef.value?.scrollToBottom()
}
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
        <span v-else class="text-sm text-ink-muted"> No context selected </span>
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
        <ChatPanel
          ref="chatPanelRef"
          :has-context="hasContext"
          :context-label="contextLabel"
          :is-folder-context="contextFolder !== null"
          :page-context="pageContext"
          @send="onSend"
          @ask-page="onAskPage"
          @cite="onCitationClick"
          @clear-page="closeViewer"
        />
      </div>

      <!-- ---------------- Resizable divider (mouse + touch + keyboard) ---------------- -->
      <div
        class="group relative w-px shrink-0 cursor-col-resize touch-none bg-line focus-visible:outline-none"
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize chat and materials panels"
        :aria-valuenow="Math.round(100 - panelWidth)"
        aria-valuemin="40"
        aria-valuemax="80"
        tabindex="0"
        @mousedown="startDrag"
        @touchstart="startTouchDrag"
        @keydown="onDividerKey"
      >
        <span
          class="absolute inset-y-0 -left-1.5 -right-1.5 transition-colors"
          :class="isDragging ? '' : 'group-hover:bg-accent/20 group-focus-visible:bg-accent/20'"
        />
        <span
          class="absolute inset-y-0 left-0 w-px transition-colors"
          :class="isDragging ? 'bg-accent' : 'group-hover:bg-accent/60 group-focus-visible:bg-accent/60'"
        />
      </div>

      <!-- ---------------- Right: Source panel ---------------- -->
      <div class="flex flex-col bg-canvas-soft/40" :style="{ width: sourceWidth }">
        <!-- Hidden file input shared by all upload entry points (multi-select) -->
        <input
          ref="fileInput"
          type="file"
          accept="application/pdf,.pdf"
          multiple
          class="hidden"
          @change="onFileSelected"
        />

        <!-- PDF Viewer (extracted verbatim into its own pane) -->
        <PdfViewerPane
          v-if="viewingDocument"
          :document="viewingDocument"
          v-model:page="viewingPage"
          :streaming="chat.streaming"
          @close="closeViewer"
          @ask-page="chatPanelRef?.scrollToBottom()"
        />

        <!-- ============ Sidebar: history + materials tree ============ -->
        <template v-else>
          <!-- Conversation history for the active subject -->
          <ConversationHistory
            v-if="contextSubject"
            :subject-id="contextSubject.id"
            class="max-h-[45%] shrink-0 border-b border-line"
            @open="onHistoryOpen"
            @new-chat="chatPanelRef?.scrollToBottom()"
          />

          <!-- is_global upload toggle + status -->
          <div class="shrink-0 border-b border-line bg-canvas-soft/40 px-3 py-2.5">
            <label class="flex cursor-pointer items-center gap-2 text-xs text-ink-muted">
              <input
                v-model="uploadIsGlobal"
                type="checkbox"
                :disabled="uploading"
                class="sr-only"
              />
              <span
                class="grid h-4 w-4 shrink-0 place-items-center rounded border transition-colors"
                :class="
                  uploadIsGlobal
                    ? 'border-accent accent-gradient text-white'
                    : 'border-line bg-surface'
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
              {{ uploadProgress || 'Uploading…' }}
            </p>
            <p v-else class="mt-2 flex items-start gap-1.5 text-xs text-ink-faint">
              <AppIcon name="sparkles" class="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent-soft" />
              Processing runs in the background — you can keep working while documents index.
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

            <!-- Upload error (may list multiple failures across a batch) -->
            <div
              v-else-if="uploadError"
              class="mt-2.5 flex items-start gap-2 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-xs text-danger"
            >
              <AppIcon name="alert" class="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span class="min-w-0 flex-1 whitespace-pre-line">{{ uploadError }}</span>
              <button
                type="button"
                class="shrink-0 font-medium underline underline-offset-2"
                aria-label="Dismiss upload error"
                @click="uploadError = ''"
              >
                Dismiss
              </button>
            </div>
          </div>

          <!-- The multi-subject tree -->
          <SubjectTree
            :selected="selectedContext"
            :active-document-id="activeDocumentId"
            class="min-h-0 flex-1 overflow-hidden"
            @select-context="onSelectContext"
            @open-document="onTreeOpenDocument"
            @new-subject="showNewSubject = true"
            @upload-into="onUploadInto"
            @close-document="closeViewer"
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
