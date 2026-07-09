<script setup lang="ts">
/**
 * Folder-tree view of a subject's materials with native HTML5 drag-and-drop.
 *
 * Responsibilities (presentation + interaction only):
 *  - Build the nested tree from the flat folders/documents lists.
 *  - Own all drag state and the descendant guard for folder reparenting.
 *  - Manage inline editing UX (rename + "new folder" name entry).
 *  - Emit semantic events upward; <ChatPage> performs the API calls + refresh
 *    so it stays the single owner of the documents/folders data.
 *
 * Moves are within the SAME subject only (the drag payload is just an id).
 */
import { computed, reactive, ref, nextTick, watch } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import UserChip from '@/components/ui/UserChip.vue'
import MaterialTreeNode from './MaterialTreeNode.vue'
import DocumentStatusChip from './DocumentStatusChip.vue'
import {
  buildTree,
  isSelfOrDescendant,
  type TreeContext,
  type TreeFolderNode,
  type DragKind,
} from './materialTree'
import type { DocumentInfo, Folder } from '@/types'

const props = defineProps<{
  folders: Folder[]
  documents: DocumentInfo[]
  activeDocumentId: number | null
  /** Folder currently selected as the chat context (highlighted), or null. */
  selectedFolderId?: number | null
  /** Disable interactions while a mutation/upload is in flight. */
  busy?: boolean
}>()

const emit = defineEmits<{
  (e: 'open-document', doc: DocumentInfo): void
  (e: 'select-folder', folderId: number): void
  (e: 'move-document', payload: { documentId: number; folderId: number | null }): void
  (e: 'move-folder', payload: { folderId: number; parentId: number | null }): void
  (e: 'create-folder', payload: { name: string; parentId: number | null }): void
  (e: 'rename-folder', payload: { folderId: number; name: string }): void
  (e: 'delete-folder', payload: { folderId: number }): void
  /** Open the file picker targeting this folder (null = subject root). */
  (e: 'upload-into', folderId: number | null): void
  /** Re-run ingestion for a failed document. */
  (e: 'retry-document', documentId: number): void
  /** Delete a document. */
  (e: 'delete-document', payload: { documentId: number; filename: string }): void
  /** Open the keyboard "Move to…" folder picker for a document. */
  (e: 'move-document-to', documentId: number): void
}>()

/** Ids of documents whose re-ingest request is currently in flight. */
const retryingDocIds = ref<Set<number>>(new Set())
function setRetrying(id: number, on: boolean) {
  const next = new Set(retryingDocIds.value)
  if (on) next.add(id)
  else next.delete(id)
  retryingDocIds.value = next
}
/** Only `completed` documents can be opened / chatted about. */
function isDocOpenable(doc: DocumentInfo): boolean {
  return doc.status === 'completed'
}

// --- Tree structure (rebuilt whenever the flat lists change) ---
const tree = computed(() => buildTree(props.folders, props.documents))

// --- Expansion state. New folders auto-expand; persist across rebuilds. ---
const expanded = reactive(new Set<number>())
// Expand every folder the first time we receive a non-empty list so the user
// sees their structure; afterwards respect manual collapse/expand.
let didInitExpand = false
watch(
  () => props.folders,
  (folders) => {
    if (!didInitExpand && folders.length > 0) {
      folders.forEach((f) => expanded.add(f.id))
      didInitExpand = true
    }
  },
  { immediate: true },
)

// --- Rename + create-folder inline editing state ---
const renamingId = ref<number | null>(null)
/** When set, an inline "new folder" input is shown under this parent (null = root). */
const creatingUnder = ref<number | null | undefined>(undefined)
const newFolderName = ref('')
const newFolderInput = ref<HTMLInputElement | null>(null)

// --- Drag state ---
const dragKind = ref<DragKind>(null)
const dragDocumentId = ref<number | null>(null)
const dragFolderId = ref<number | null>(null)
const dropTargetFolderId = ref<number | null>(null)
/** True when the ROOT drop zone is the active drop target. */
const rootIsDropTarget = ref(false)
/**
 * Set when a folder row's dragleave has scheduled a deferred highlight clear.
 * A subsequent dragover cancels it — this is what keeps the drop highlight from
 * flickering as the pointer moves between a folder row and its sibling doc rows.
 */
let pendingLeaveClear = false

function clearDrag() {
  dragKind.value = null
  dragDocumentId.value = null
  dragFolderId.value = null
  dropTargetFolderId.value = null
  rootIsDropTarget.value = false
  pendingLeaveClear = false
}

/**
 * Whether the current drag may be dropped onto `targetFolderId`.
 * - Documents can drop anywhere except their current folder (no-op).
 * - Folders cannot drop onto themselves or a descendant, nor onto their
 *   current parent (no-op).
 */
function canDropOnFolder(targetFolderId: number): boolean {
  if (props.busy) return false
  if (dragKind.value === 'document') {
    const doc = props.documents.find((d) => d.id === dragDocumentId.value)
    return !!doc && doc.folder_id !== targetFolderId
  }
  if (dragKind.value === 'folder' && dragFolderId.value != null) {
    if (isSelfOrDescendant(props.folders, dragFolderId.value, targetFolderId)) return false
    const folder = props.folders.find((f) => f.id === dragFolderId.value)
    return !!folder && folder.parent_id !== targetFolderId
  }
  return false
}

function canDropOnRoot(): boolean {
  if (props.busy) return false
  if (dragKind.value === 'document') {
    const doc = props.documents.find((d) => d.id === dragDocumentId.value)
    return !!doc && doc.folder_id !== null
  }
  if (dragKind.value === 'folder' && dragFolderId.value != null) {
    const folder = props.folders.find((f) => f.id === dragFolderId.value)
    return !!folder && folder.parent_id !== null
  }
  return false
}

// --- Context object handed to every node ---
// Reactive reads are exposed as getters (not computed() wrappers) so the type
// is plain values and templates still track them reactively on access.
const ctx: TreeContext = {
  expanded,
  get activeDocumentId() {
    return props.activeDocumentId
  },
  get selectedFolderId() {
    return props.selectedFolderId ?? null
  },
  get renamingId() {
    return renamingId.value
  },
  get creatingUnderId() {
    return creatingUnder.value
  },
  get dragKind() {
    return dragKind.value
  },
  get dragDocumentId() {
    return dragDocumentId.value
  },
  get dragFolderId() {
    return dragFolderId.value
  },
  get dropTargetFolderId() {
    return dropTargetFolderId.value
  },

  toggleFolder(id: number) {
    if (expanded.has(id)) expanded.delete(id)
    else expanded.add(id)
  },

  openDocument(doc: DocumentInfo) {
    // Guard: only completed documents are viewable/chattable.
    if (!isDocOpenable(doc)) return
    emit('open-document', doc)
  },
  retryDocument(documentId: number) {
    emit('retry-document', documentId)
  },
  deleteDocument(documentId: number, filename: string) {
    emit('delete-document', { documentId, filename })
  },
  moveDocumentTo(documentId: number) {
    emit('move-document-to', documentId)
  },
  isRetrying(documentId: number) {
    return retryingDocIds.value.has(documentId)
  },

  selectFolder(id: number) {
    emit('select-folder', id)
  },

  startRename(id: number) {
    creatingUnder.value = undefined
    renamingId.value = id
  },
  cancelRename() {
    renamingId.value = null
  },
  renameFolder(id: number, name: string) {
    renamingId.value = null
    emit('rename-folder', { folderId: id, name })
  },
  deleteFolder(id: number) {
    emit('delete-folder', { folderId: id })
  },
  createFolderUnder(parentId: number) {
    expanded.add(parentId)
    openCreateFolder(parentId)
  },
  submitCreateFolder(name: string) {
    const parentId = creatingUnder.value
    creatingUnder.value = undefined
    newFolderName.value = ''
    if (name && parentId !== undefined) {
      emit('create-folder', { name, parentId })
    }
  },
  cancelCreateFolder() {
    creatingUnder.value = undefined
    newFolderName.value = ''
  },
  uploadInto(folderId: number) {
    emit('upload-into', folderId)
  },

  startDocumentDrag(docId: number, e: DragEvent) {
    if (props.busy) return
    dragKind.value = 'document'
    dragDocumentId.value = docId
    if (e.dataTransfer) {
      e.dataTransfer.effectAllowed = 'move'
      // Some browsers require data to be set for the drag to start.
      e.dataTransfer.setData('text/plain', `document:${docId}`)
    }
  },
  startFolderDrag(folderId: number, e: DragEvent) {
    if (props.busy) return
    dragKind.value = 'folder'
    dragFolderId.value = folderId
    if (e.dataTransfer) {
      e.dataTransfer.effectAllowed = 'move'
      e.dataTransfer.setData('text/plain', `folder:${folderId}`)
    }
  },
  endDrag() {
    clearDrag()
  },
  onFolderDragOver(folderId: number, e: DragEvent) {
    if (!dragKind.value) return
    if (canDropOnFolder(folderId)) {
      e.preventDefault()
      if (e.dataTransfer) e.dataTransfer.dropEffect = 'move'
      // A fresh dragover cancels any pending "clear" from a sibling row's leave,
      // which is what previously caused the highlight to flicker when the pointer
      // crossed from a folder row onto one of its (sibling) document rows.
      pendingLeaveClear = false
      dropTargetFolderId.value = folderId
      rootIsDropTarget.value = false
    }
  },
  onFolderDragLeave(folderId: number, e: DragEvent) {
    // Only clear if we actually left this row (ignore child enter/leave noise).
    const related = e.relatedTarget as Node | null
    const current = e.currentTarget as HTMLElement
    if (related && current.contains(related)) return
    // Defer the clear by a microtask: because a folder row and its document rows
    // are SEPARATE sibling elements that map to the same folder id, moving between
    // them fires leave-then-over. Deferring lets the follow-up dragover cancel the
    // clear, so the highlight stays steady instead of flickering.
    if (dropTargetFolderId.value !== folderId) return
    pendingLeaveClear = true
    queueMicrotask(() => {
      if (pendingLeaveClear && dropTargetFolderId.value === folderId) {
        dropTargetFolderId.value = null
      }
      pendingLeaveClear = false
    })
  },
  onDropOnFolder(folderId: number, e: DragEvent) {
    e.preventDefault()
    if (!canDropOnFolder(folderId)) {
      clearDrag()
      return
    }
    if (dragKind.value === 'document' && dragDocumentId.value != null) {
      emit('move-document', { documentId: dragDocumentId.value, folderId })
    } else if (dragKind.value === 'folder' && dragFolderId.value != null) {
      emit('move-folder', { folderId: dragFolderId.value, parentId: folderId })
    }
    clearDrag()
  },
}

// --- Root drop zone handlers (move to subject root) ---
function onRootDragOver(e: DragEvent) {
  if (!dragKind.value) return
  if (canDropOnRoot()) {
    e.preventDefault()
    if (e.dataTransfer) e.dataTransfer.dropEffect = 'move'
    rootIsDropTarget.value = true
    dropTargetFolderId.value = null
  }
}
function onRootDragLeave(e: DragEvent) {
  const related = e.relatedTarget as Node | null
  const current = e.currentTarget as HTMLElement
  if (related && current.contains(related)) return
  rootIsDropTarget.value = false
}
function onRootDrop(e: DragEvent) {
  e.preventDefault()
  if (!canDropOnRoot()) {
    clearDrag()
    return
  }
  if (dragKind.value === 'document' && dragDocumentId.value != null) {
    emit('move-document', { documentId: dragDocumentId.value, folderId: null })
  } else if (dragKind.value === 'folder' && dragFolderId.value != null) {
    emit('move-folder', { folderId: dragFolderId.value, parentId: null })
  }
  clearDrag()
}

// Root documents are also draggable leaves.
function onRootDocDragStart(docId: number, e: DragEvent) {
  ctx.startDocumentDrag(docId, e)
}

// --- Inline "new folder" creation ---
async function openCreateFolder(parentId: number | null) {
  renamingId.value = null
  creatingUnder.value = parentId
  newFolderName.value = ''
  await nextTick()
  newFolderInput.value?.focus()
}
function commitCreateFolder() {
  const name = newFolderName.value.trim()
  const parentId = creatingUnder.value
  creatingUnder.value = undefined
  newFolderName.value = ''
  if (name && parentId !== undefined) {
    emit('create-folder', { name, parentId })
  }
}
function cancelCreateFolder() {
  creatingUnder.value = undefined
  newFolderName.value = ''
}

const isEmpty = computed(
  () => tree.value.rootFolders.length === 0 && tree.value.rootDocuments.length === 0,
)

// Expose helpers for the parent toolbar (create a root folder, upload to root)
// and per-document retry state so the parent can toggle spinners on re-ingest.
defineExpose({
  createRootFolder: () => openCreateFolder(null),
  setRetrying,
})
</script>

<template>
  <div class="flex h-full flex-col">
    <!-- ============ Tree body (the whole thing is the root drop zone) ============ -->
    <div
      class="scroll-thin relative flex-1 overflow-y-auto px-2 py-2"
      :class="rootIsDropTarget ? 'rounded-lg bg-accent/5 ring-1 ring-inset ring-accent/40' : ''"
      @dragover="onRootDragOver"
      @dragleave="onRootDragLeave"
      @drop="onRootDrop"
    >
      <!-- Empty state -->
      <div
        v-if="isEmpty && creatingUnder === undefined"
        class="flex h-full flex-col items-center justify-center px-6 text-center"
      >
        <span
          class="grid h-12 w-12 place-items-center rounded-xl border border-line bg-surface text-ink-muted"
        >
          <AppIcon name="folder" class="h-6 w-6" />
        </span>
        <p class="mt-3 text-sm text-ink-muted">No materials yet.</p>
        <p class="mt-1 text-xs text-ink-faint">
          Hover this Space and use the upload or new-folder action to add materials.
        </p>
      </div>

      <ul v-else class="space-y-0.5">
        <!-- Root folders (recursive) -->
        <MaterialTreeNode
          v-for="folder in tree.rootFolders"
          :key="`f-${folder.id}`"
          :node="(folder as TreeFolderNode)"
          :depth="0"
          :ctx="ctx"
        />

        <!-- Inline new-folder input at root -->
        <li v-if="creatingUnder === null" class="flex items-center gap-2 rounded-lg pl-2 pr-1">
          <AppIcon name="folder" class="h-4 w-4 shrink-0 text-accent-soft" />
          <form class="flex min-w-0 flex-1 items-center py-1" @submit.prevent="commitCreateFolder">
            <input
              ref="newFolderInput"
              v-model="newFolderName"
              type="text"
              placeholder="New folder name…"
              class="min-w-0 flex-1 rounded-md border border-accent/50 bg-surface px-2 py-1 text-sm text-ink placeholder:text-ink-faint focus:outline-none"
              @keydown.esc.prevent="cancelCreateFolder"
              @blur="commitCreateFolder"
            />
          </form>
        </li>

        <!-- Root documents (leaf rows, draggable) -->
        <li
          v-for="doc in tree.rootDocuments"
          :key="`d-${doc.id}`"
          class="group/doc relative flex items-center gap-2 rounded-lg pl-2 pr-1 transition-colors"
          :class="
            activeDocumentId === doc.id
              ? 'bg-accent/15 ring-1 ring-inset ring-accent/40'
              : 'hover:bg-surface-soft'
          "
          draggable="true"
          @dragstart.stop="onRootDocDragStart(doc.id, $event)"
          @dragend="ctx.endDrag()"
        >
          <button
            type="button"
            class="flex min-w-0 flex-1 items-center gap-2 py-2 text-left disabled:cursor-default"
            :disabled="doc.status !== 'completed'"
            :title="
              doc.status === 'completed'
                ? undefined
                : doc.status === 'failed'
                  ? 'Processing failed — retry to make this document chattable.'
                  : 'Still processing — you can open it once ingestion completes.'
            "
            @click="ctx.openDocument(doc)"
          >
            <span class="grid h-5 w-5 shrink-0 place-items-center text-ink-muted">
              <AppIcon name="file" class="h-4 w-4" />
            </span>
            <span class="min-w-0 flex-1">
              <span
                class="flex items-center gap-1.5 truncate text-sm group-hover/doc:text-ink"
                :class="[
                  activeDocumentId === doc.id ? '!text-ink' : '',
                  doc.status === 'completed' ? 'text-ink-soft' : 'text-ink-muted',
                ]"
              >
                <span class="truncate">{{ doc.filename }}</span>
                <AppIcon
                  v-if="doc.is_global"
                  name="globe"
                  class="h-3 w-3 shrink-0 text-ink-faint"
                />
              </span>
              <span class="mt-0.5 flex items-center gap-1.5">
                <DocumentStatusChip
                  v-if="doc.status !== 'completed' || doc.error_message"
                  :doc="doc"
                  :retrying="ctx.isRetrying(doc.id)"
                  @retry="ctx.retryDocument(doc.id)"
                />
                <span class="text-xs text-ink-faint">
                  {{ doc.total_pages }} page{{ doc.total_pages === 1 ? '' : 's' }}
                </span>
              </span>
              <!-- v3 (S5): uploader attribution chip (D5) — who added this. -->
              <span
                v-if="doc.uploaded_by !== undefined"
                class="mt-0.5 flex min-w-0"
                title="Added by"
              >
                <UserChip :user="doc.uploaded_by" size="xs" :link="false" />
              </span>
            </span>
          </button>

          <!-- Row actions (reveal on hover / focus) -->
          <div
            class="flex shrink-0 items-center gap-0.5 opacity-0 transition-opacity group-hover/doc:opacity-100 focus-within:opacity-100"
          >
            <button
              type="button"
              class="grid h-6 w-6 place-items-center rounded text-ink-faint transition-colors hover:bg-surface-hover hover:text-accent-soft"
              title="Move to…"
              aria-label="Move document to another folder"
              @click.stop="ctx.moveDocumentTo(doc.id)"
            >
              <AppIcon name="move" class="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              class="grid h-6 w-6 place-items-center rounded text-ink-faint transition-colors hover:bg-surface-hover hover:text-danger"
              title="Delete document"
              aria-label="Delete document"
              @click.stop="ctx.deleteDocument(doc.id, doc.filename)"
            >
              <AppIcon name="trash" class="h-3.5 w-3.5" />
            </button>
          </div>
        </li>
      </ul>

      <!-- Subtle hint shown while dragging: drop here to move to root -->
      <p
        v-if="dragKind && rootIsDropTarget"
        class="pointer-events-none mt-2 text-center text-xs font-medium text-accent-soft"
      >
        Drop here to move to the subject root
      </p>
    </div>
  </div>
</template>
