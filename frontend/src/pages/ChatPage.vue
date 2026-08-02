<script setup lang="ts">
/**
 * ChatPage — the ChatGPT-style study-chat experience (Session 4 redesign).
 *
 * Three regions:
 *   ConversationSidebar (LEFT)  – global cross-space conversation list, grouped
 *                                 by recency, search + New chat + rename/delete,
 *                                 collapsible & width-persisted.
 *   ChatPanel          (CENTER) – messages + streaming assistant + composer.
 *   MaterialsPanel     (RIGHT)  – Space switcher, an "Add material" CTA (opens
 *                                 Session 3's UploadModal), and the materials
 *                                 tree. The DocumentViewer layers OVER this
 *                                 panel as an overlay so opening a citation
 *                                 never nukes it.
 *
 * Chat state lives in the Pinia chat store so it survives refreshes / switches.
 *
 * v4 (07): the page mounts NO header of its own. `meta.shell === 'full'` makes
 * DefaultLayout render the one `AppHeader` and hand this page a
 * `h-[calc(100dvh-var(--app-header-h))]` box, and the Space/folder/document
 * breadcrumb is published through `useHeaderContext` (ORCHESTRATOR C2).
 */
import { ref, onMounted, onUnmounted, watch, watchEffect, computed } from 'vue'
import { useRoute } from 'vue-router'
import { ApiError } from '@/api/client'
import { useMaterialsStore } from '@/stores/materials'
import { useChatStore } from '@/stores/chat'
import { useToast } from '@/composables/useToast'
import { useHeaderContext, type HeaderCrumb } from '@/composables/useHeaderContext'
import type { AiProvider, ChatScope, DocumentInfo, SourceReference } from '@/types'
import type { SelectionContext } from '@/components/chat/SubjectTree.vue'
import { folderScope, pageScope, subjectScope } from '@/components/chat/chatScope'
import AppIcon from '@/components/ui/AppIcon.vue'
import ConversationSidebar from '@/components/chat/ConversationSidebar.vue'
import MaterialsPanel from '@/components/chat/MaterialsPanel.vue'
import ChatPanel from '@/components/chat/ChatPanel.vue'
import DocumentViewer from '@/components/chat/DocumentViewer.vue'
import UploadModal from '@/components/chat/UploadModal.vue'
import NewSubjectModal from '@/components/home/NewSubjectModal.vue'

const route = useRoute()
const materials = useMaterialsStore()
const chat = useChatStore()
const toast = useToast()

// --- Chat context selection (the ONLY thing needed to start chatting) ---
// A subject (folderId null) or a specific folder within a subject.
const selectedContext = ref<SelectionContext | null>(null)

/** True when a deep-linked /chat/:owner/:subjectSlug didn't match any Space. */
const spaceNotFound = ref(false)

/**
 * Set while opening a conversation from the sidebar, so the subject-change watch
 * doesn't ALSO auto-restore that Space's last conversation and clobber the one
 * the user actually clicked.
 */
const openingConversation = ref(false)

// Document viewer state (document + 0-based page). Rendered as an overlay over
// the materials panel; the pane owns authenticated fetching.
const viewingDocument = ref<DocumentInfo | null>(null)
const viewingPage = ref(0)

/** Id of the document currently open in the viewer (highlights it in the tree). */
const activeDocumentId = computed(() => viewingDocument.value?.id ?? null)

// --- Upload state: the UploadModal (Session 3) owns file selection, per-file
// progress, the public/private visibility choice, and the 403 disambiguation.
const showUploadModal = ref(false)
const uploadTargetSubjectId = ref<number | null>(null)
const uploadTargetFolderId = ref<number | null>(null)
const uploadTargetSubject = computed(() =>
  uploadTargetSubjectId.value !== null
    ? (materials.subjects.find((s) => s.id === uploadTargetSubjectId.value) ?? null)
    : null,
)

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
// ============================================================
// Chat scope (v5 · report #10)
// ============================================================
// The composer's scope is EXPLICIT and lives in the store (so a conversation can
// restore it on open). What used to live here was a `pageContext` computed off
// "is any document open in the viewer" — which silently rerouted every message
// to the vision agent the moment you opened a document to read it. That
// derivation is gone: opening a document now only *offers* to focus it.
/** Folders/documents of the active Space, offered in the scope picker. */
const scopeFolders = computed(() =>
  contextSubject.value ? materials.materialsFor(contextSubject.value.id).folders : [],
)
const scopeDocuments = computed(() =>
  contextSubject.value ? materials.materialsFor(contextSubject.value.id).documents : [],
)

/** The scope bar picked a new scope. */
function onScopeChange(next: ChatScope) {
  chat.setScope(next)
}

/**
 * Re-assert the folder scope implied by the tree selection. Called after a Space
 * switch restores that Space's last conversation (which also restores ITS scope)
 * so clicking a folder in a not-yet-active Space still ends up folder-scoped.
 */
function syncFolderScope() {
  const ctx = selectedContext.value
  if (!ctx || ctx.folderId === null) return
  const folder = materials.materialsFor(ctx.subjectId).folders.find(
    (f) => f.id === ctx.folderId,
  )
  chat.setScope(folder ? folderScope(folder) : subjectScope())
}

// "This page" means the page you are looking at: turning the page in the viewer
// moves a `page` scope with it (and its label's 1-based number). Any other scope
// is left alone — paging through a document must not re-scope the chat.
watch(viewingPage, (page) => {
  const doc = viewingDocument.value
  if (!doc || chat.scope.kind !== 'page') return
  if (chat.scope.document_id !== doc.id) return
  chat.setScope(pageScope(doc, page))
})

// Zero-completed-materials hint: only once the Space's materials have loaded so
// the hint doesn't flash before we know what's indexed.
const activeMaterials = computed(() =>
  contextSubject.value ? materials.materialsFor(contextSubject.value.id) : null,
)
const noIndexedMaterials = computed(() => {
  const m = activeMaterials.value
  return (
    !!m && m.loaded && m.documents.filter((d) => d.status === 'completed').length === 0
  )
})

// ============================================================
// Header breadcrumb (ORCHESTRATOR C2)
// ============================================================
// The one AppHeader renders whatever we publish here: the active Space (linking
// to its workbench), then the open document, or the scoping folder when no
// document is open. `route.fullPath` is read on purpose — the router clears the
// crumbs on every navigation, so an in-page navigation (`?c=<id>`) has to
// re-publish them.
const { setCrumbs } = useHeaderContext()
watchEffect(() => {
  void route.fullPath
  const subject = contextSubject.value
  if (!subject) {
    setCrumbs([])
    return
  }
  const crumbs: HeaderCrumb[] = [
    {
      label: subject.name,
      icon: 'book',
      to: subject.owner_username
        ? {
            name: 'space',
            params: { owner: subject.owner_username, subjectSlug: subject.slug },
          }
        : undefined,
    },
  ]
  if (viewingDocument.value) {
    crumbs.push({ label: viewingDocument.value.filename, icon: 'file' })
  } else if (contextFolder.value) {
    crumbs.push({ label: contextFolder.value.name, icon: 'folder-open' })
  }
  setCrumbs(crumbs)
})

// Load subjects + the global conversation list on mount. A
// /chat/:owner/:subjectSlug preselects the matching Space (slugs are unique per
// owner, so match on BOTH), or surfaces a "space not found" notice.
onMounted(async () => {
  try {
    await materials.loadSubjects()
  } catch (e) {
    console.error('Failed to load subjects:', e)
    toast.error('Could not load your Spaces.')
    return
  }
  // Global sidebar list — surface load failures instead of silently showing
  // "No chats yet" on a transient error (audit fix).
  chat.loadAllConversations().catch((e) => {
    toast.error(e instanceof ApiError ? e.message : 'Could not load your chats.')
  })

  const owner = route.params.owner as string | undefined
  const slug = route.params.subjectSlug as string | undefined
  if (owner && slug) {
    const match = materials.subjects.find(
      (s) => s.owner_username === owner && s.slug === slug,
    )
    if (match) {
      // v3 (S5): the Home dashboard deep-links a specific recent conversation as
      // `/chat/:owner/:slug?c=<id>`. When present, open THAT conversation instead
      // of restoring the Space's last one (the openingConversation guard stops the
      // subject-change watch from also restoring — same pattern as the sidebar).
      const convParam = Number(route.query.c)
      const openConvId = Number.isFinite(convParam) && convParam > 0 ? convParam : null
      if (openConvId !== null) {
        openingConversation.value = true
        selectedContext.value = { subjectId: match.id, folderId: null }
        materials.ensureMaterials(match.id)
        try {
          await chat.openConversation(match.id, openConvId)
          chatPanelRef.value?.scrollToBottom()
        } catch {
          // The conversation may be gone — fall back to the Space's last one.
          await chat.restoreLastConversation(match.id).catch(() => {})
        } finally {
          openingConversation.value = false
        }
      } else {
        selectedContext.value = { subjectId: match.id, folderId: null }
        materials.ensureMaterials(match.id)
      }
    } else {
      spaceNotFound.value = true
      toast.error('Space not found.')
    }
  }
})

// Stop every ingestion-status poll when leaving the chat page so timers don't leak.
onUnmounted(() => {
  materials.stopAllPolling()
})

// On subject change: warm materials and restore that Space's last conversation
// (unless the sidebar is opening a specific one). A folder change (same subject)
// does NOT wipe the conversation — folder only scopes the NEXT message.
watch(
  () => selectedContext.value?.subjectId ?? null,
  async (subjectId, prevSubjectId) => {
    if (subjectId === prevSubjectId) return
    if (subjectId === null) {
      chat.reset()
      return
    }
    materials.ensureMaterials(subjectId)
    if (openingConversation.value) return
    await chat.restoreLastConversation(subjectId)
    // Restoring a conversation also restores its scope, which would otherwise
    // silently drop a folder the user just clicked in a not-yet-active Space.
    syncFolderScope()
  },
  { immediate: true },
)

// ============================================================
// Resizable panel — the CENTER/RIGHT split (percentage for the right panel)
// persists to localStorage. The left ConversationSidebar owns its own width.
// ============================================================
const PANEL_WIDTH_KEY = 'papermind_chat_panel_width'
/**
 * v4 (07): the old 20–60 clamp defaulting to 38 gave a ~520px reading pane on a
 * 1440px screen — an A4 page there is a thumbnail. 46% of a 1512px viewport is
 * ~695px, so an A4 page at 1:√2 renders ~660×933: a genuinely full page. The
 * ceiling goes to 78 (~1180px) so "maximize" is worth pressing.
 */
const MIN_PANEL = 25
const MAX_PANEL = 78
const DEFAULT_PANEL = 46
/** Width the pane jumps to the first time a document is opened (see below). */
const DOC_PANEL = 55

/** True when the user has ever expressed a width preference (stored value). */
function hasStoredPanelWidth(): boolean {
  try {
    return localStorage.getItem(PANEL_WIDTH_KEY) !== null
  } catch {
    return false
  }
}

function readPanelWidth(): number {
  try {
    const raw = localStorage.getItem(PANEL_WIDTH_KEY)
    const n = raw !== null ? Number(raw) : NaN
    if (Number.isFinite(n)) return Math.max(MIN_PANEL, Math.min(MAX_PANEL, n))
  } catch {
    /* ignore storage failures */
  }
  return DEFAULT_PANEL
}

const panelWidth = ref(readPanelWidth())
/** Never auto-size over a width the user chose themselves. */
const userSizedPanel = ref(hasStoredPanelWidth())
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
  userSizedPanel.value = true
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
  e.preventDefault()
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

// --- Maximize toggle (driven from the viewer toolbar) ---
const preMaximizeWidth = ref<number | null>(null)
const panelMaximized = computed(() => panelWidth.value >= MAX_PANEL - 0.5)

function toggleMaximizePanel() {
  if (panelMaximized.value) {
    panelWidth.value = preMaximizeWidth.value ?? DEFAULT_PANEL
    preMaximizeWidth.value = null
  } else {
    preMaximizeWidth.value = panelWidth.value
    panelWidth.value = MAX_PANEL
  }
  persistPanelWidth()
}

/**
 * First document a user ever opens: widen the pane so the page actually fills
 * it. Only for readers who have never dragged the divider — a stored width is a
 * deliberate choice and is never overridden.
 */
watch(
  () => viewingDocument.value?.id ?? null,
  (documentId) => {
    if (documentId === null || userSizedPanel.value) return
    if (panelWidth.value < DOC_PANEL) panelWidth.value = DOC_PANEL
  },
)

// ============================================================
// Context selection + document open (from the materials panel)
// ============================================================
/**
 * Tree selection. Picking a Space widens the scope back to the whole space;
 * picking a folder scopes to that folder AND labels the chip with its name — the
 * folder scope shipped before v5, it just had nothing on screen saying so.
 */
function onSelectContext(ctx: SelectionContext) {
  spaceNotFound.value = false
  selectedContext.value = ctx
  if (ctx.folderId === null) chat.setScope(subjectScope())
  else syncFolderScope()
}

/**
 * Tree document row: open the viewer, and NOTHING else. Scoping the chat to the
 * document is offered by the scope bar ("Focus {filename}") rather than done
 * behind the user's back — auto-scoping here is the mistake #10 was about.
 */
function onTreeOpenDocument(payload: { subjectId: number; doc: DocumentInfo }) {
  openDocument(payload.doc)
}

// ============================================================
// Conversation sidebar events
// ============================================================
/** Open a conversation from the global sidebar: switch Space + load it. */
async function onOpenConversation(payload: { subjectId: number; id: number }) {
  openingConversation.value = true
  spaceNotFound.value = false
  if (selectedContext.value?.subjectId !== payload.subjectId) {
    selectedContext.value = { subjectId: payload.subjectId, folderId: null }
    materials.ensureMaterials(payload.subjectId)
  }
  try {
    await chat.openConversation(payload.subjectId, payload.id)
    chatPanelRef.value?.scrollToBottom()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : 'Could not open the conversation.')
  } finally {
    openingConversation.value = false
  }
}

/** "New chat" from the sidebar: clear the pane for the active Space. */
function onNewChatFromSidebar() {
  const ctx = selectedContext.value
  if (ctx) chat.newChat(ctx.subjectId)
  else chat.reset()
  chatPanelRef.value?.scrollToBottom()
}

// ============================================================
// Upload — open the self-contained UploadModal targeting a Space/folder.
// ============================================================
function onUploadInto(payload: { subjectId: number; folderId: number | null }) {
  uploadTargetSubjectId.value = payload.subjectId
  uploadTargetFolderId.value = payload.folderId
  materials.ensureMaterials(payload.subjectId)
  showUploadModal.value = true
}

/** "Add material" from the empty-materials hint in the chat panel. */
function onAddMaterialFromChat() {
  const ctx = selectedContext.value
  if (!ctx) return
  onUploadInto({ subjectId: ctx.subjectId, folderId: ctx.folderId })
}

function closeUploadModal() {
  showUploadModal.value = false
  uploadTargetSubjectId.value = null
  uploadTargetFolderId.value = null
}

// ============================================================
// New subject
// ============================================================
async function onNewSubjectCreated(subjectId: number) {
  showNewSubject.value = false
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
// `provider` is the composer's per-request override (null = account default);
// it rides along on every send so the picked model applies to THIS turn only.
// ONE send path (ORCHESTRATOR C4): the active scope decides the endpoint. A
// `page` turn carries its own document id, so it borrows that document's Space
// for bookkeeping (last-open conversation + history refresh) when the tree has
// no Space selected.
async function onSend(message: string, provider: AiProvider | null = null) {
  const scope = chat.scope
  const subjectId =
    selectedContext.value?.subjectId ??
    (scope.kind === 'page' ? (viewingDocument.value?.subject_id ?? null) : null)
  if (subjectId === null) return
  try {
    await chat.sendMessage({ message, subjectId, scope, provider })
  } catch (e) {
    if (!(e instanceof ApiError && e.status === 403)) {
      console.error('Chat failed:', e)
    }
  }
}

/**
 * The viewer's "Ask about this page" button. Before v5 this only scrolled the
 * chat panel — the label was a lie. Now it does what it says: set a `page`
 * scope on the document + page being read, then hand the user the composer.
 * PDF-only, because the vision agent renders a page image (the endpoint 422s on
 * anything else; the button is already PDF-gated in the pane).
 */
function onAskPage() {
  const doc = viewingDocument.value
  if (!doc || doc.file_type !== 'pdf') return
  chat.setScope(pageScope(doc, viewingPage.value))
  chatPanelRef.value?.scrollToBottom()
  chatPanelRef.value?.focusComposer()
}

/** Retry a failed assistant turn: drop the failed pair, re-send the user text. */
function onRetry(provider: AiProvider | null = null) {
  const text = chat.popFailedTurnForRetry()
  if (text) onSend(text, provider)
}

// ============================================================
// Document viewer + citations
// ============================================================
function openDocument(doc: DocumentInfo, page = 0) {
  viewingDocument.value = doc
  viewingPage.value = page
}

function closeViewer() {
  viewingDocument.value = null
}

// Resolve a citation against the cached documents of the source's subject.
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
</script>

<template>
  <div class="flex h-full flex-col text-ink" data-testid="chat-page">
    <!-- DefaultLayout owns the header and hands this page the full
         `h-[calc(100dvh-var(--app-header-h))]` box (meta.shell === 'full'), so
         the page is just a column that fills its parent — no `h-screen`, which
         would overflow by the header's height. -->

    <!-- "Space not found" notice for an unknown deep link. -->
    <div
      v-if="spaceNotFound"
      class="flex shrink-0 items-center gap-2 border-b border-danger/30 bg-danger/10 px-4 py-2 text-sm text-danger"
    >
      <AppIcon name="alert" class="h-4 w-4 shrink-0" />
      <span class="min-w-0 flex-1">That Space could not be found — it may have been deleted. Pick a Space from the panel to keep going.</span>
      <button
        type="button"
        class="shrink-0 font-medium underline underline-offset-2"
        @click="spaceNotFound = false"
      >
        Dismiss
      </button>
    </div>

    <!-- ============ Body: sidebar + (chat | materials) ============ -->
    <div class="flex flex-1 overflow-hidden">
      <!-- LEFT: global conversation sidebar -->
      <ConversationSidebar @open="onOpenConversation" @new-chat="onNewChatFromSidebar" />

      <!-- CENTER + RIGHT: resizable two-panel area -->
      <div
        ref="containerRef"
        class="flex min-w-0 flex-1 overflow-hidden"
        :class="{ 'cursor-col-resize select-none': isDragging }"
      >
        <!-- Center: chat -->
        <div class="flex min-w-0 flex-col" :style="{ width: chatWidth }">
          <ChatPanel
            ref="chatPanelRef"
            :has-context="hasContext"
            :context-label="contextLabel"
            :scope="chat.scope"
            :folders="scopeFolders"
            :documents="scopeDocuments"
            :open-document="viewingDocument"
            :open-page="viewingPage"
            :no-indexed-materials="noIndexedMaterials"
            @send="onSend"
            @cite="onCitationClick"
            @update:scope="onScopeChange"
            @retry="onRetry"
            @add-material="onAddMaterialFromChat"
          />
        </div>

        <!-- Resizable divider (mouse + touch + keyboard) -->
        <div
          class="group relative w-px shrink-0 cursor-col-resize touch-none bg-line focus-visible:outline-none"
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize chat and materials panels"
          :aria-valuenow="Math.round(panelWidth)"
          :aria-valuemin="MIN_PANEL"
          :aria-valuemax="MAX_PANEL"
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

        <!-- Right: materials panel, with the document viewer as an overlay so
             opening a citation doesn't nuke the tree. -->
        <div class="relative flex min-w-0 flex-col" :style="{ width: sourceWidth }">
          <MaterialsPanel
            :selected="selectedContext"
            :active-subject="contextSubject"
            :active-document-id="activeDocumentId"
            @select-context="onSelectContext"
            @open-document="onTreeOpenDocument"
            @new-subject="showNewSubject = true"
            @upload-into="onUploadInto"
            @close-document="closeViewer"
          />

          <!-- Document viewer overlay (pdf / image / markdown / text) -->
          <div v-if="viewingDocument" class="absolute inset-0 z-10 flex flex-col bg-canvas">
            <DocumentViewer
              :document="viewingDocument"
              v-model:page="viewingPage"
              :streaming="chat.streaming"
              :maximized="panelMaximized"
              @close="closeViewer"
              @ask-page="onAskPage"
              @toggle-maximize="toggleMaximizePanel"
            />
          </div>
        </div>
      </div>
    </div>

    <!-- New subject modal -->
    <NewSubjectModal
      v-if="showNewSubject"
      @close="showNewSubject = false"
      @created="(subject) => onNewSubjectCreated(subject.id)"
    />

    <!-- Multi-format upload dialog (visibility choice only in a public Space). -->
    <UploadModal
      v-if="showUploadModal && uploadTargetSubjectId !== null"
      :subject-id="uploadTargetSubjectId"
      :subject-is-global="uploadTargetSubject?.is_global ?? false"
      :subject-name="uploadTargetSubject?.name"
      :folder-id="uploadTargetFolderId"
      @close="closeUploadModal"
    />
  </div>
</template>
