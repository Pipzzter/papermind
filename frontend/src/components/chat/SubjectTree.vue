<script setup lang="ts">
/**
 * Multi-subject materials tree for the chat page.
 *
 * Renders every subject the user has as a top-level, expandable row. Expanding a
 * subject LAZY-LOADS its folders + documents (via the materials store, cached
 * per subject). Each subject's folders/documents are rendered with the existing
 * <MaterialTree>.
 *
 * Two distinct affordances on rows:
 *  - Clicking a SUBJECT row  -> selects that whole subject as the chat context.
 *  - Clicking a FOLDER row    -> selects that folder as the chat context.
 *  - Clicking a DOCUMENT row  -> opens it in the PDF viewer (context unchanged).
 *
 * Folder create/rename/delete + drag-and-drop moves are performed here through
 * the store (they stay WITHIN a single subject — the tree only ever moves ids
 * inside one subject's <MaterialTree>). Uploads are delegated upward to the
 * parent (which owns the Gemini-key banner + is_global toggle).
 */
import { ref, computed } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import MaterialTree from './MaterialTree.vue'
import MoveDocumentModal from './MoveDocumentModal.vue'
import ConfirmModal from '@/components/ui/ConfirmModal.vue'
import { useMaterialsStore } from '@/stores/materials'
import { ApiError } from '@/api/client'
import type { Subject, DocumentInfo } from '@/types'

/** The active chat context: a whole subject (folderId null) or one folder. */
export interface SelectionContext {
  subjectId: number
  folderId: number | null
}

const props = defineProps<{
  /** The currently-selected chat context, or null when nothing is picked. */
  selected: SelectionContext | null
  /** Document currently open in the PDF viewer (highlighted in its subject). */
  activeDocumentId: number | null
}>()

const emit = defineEmits<{
  (e: 'select-context', ctx: SelectionContext): void
  (e: 'open-document', payload: { subjectId: number; doc: DocumentInfo }): void
  (e: 'new-subject'): void
  /** Open the file picker for this subject/folder (null folder = subject root). */
  (e: 'upload-into', payload: { subjectId: number; folderId: number | null }): void
  /** The document open in the viewer was deleted — ask the parent to close it. */
  (e: 'close-document'): void
}>()

const store = useMaterialsStore()

// --- Subject expansion. Expanding lazy-loads that subject's materials. ---
const expandedSubjects = ref(new Set<number>())

async function toggleSubject(subjectId: number) {
  if (expandedSubjects.value.has(subjectId)) {
    expandedSubjects.value.delete(subjectId)
  } else {
    expandedSubjects.value.add(subjectId)
    // Lazy-load on first expand (no-op if already cached).
    await store.ensureMaterials(subjectId)
  }
  // Force reactivity for the Set (Vue tracks .has via the ref replacement).
  expandedSubjects.value = new Set(expandedSubjects.value)
}

function isSubjectExpanded(subjectId: number): boolean {
  return expandedSubjects.value.has(subjectId)
}

/** Select a whole subject as the context (and expand it so its tree shows). */
async function selectSubject(subject: Subject) {
  emit('select-context', { subjectId: subject.id, folderId: null })
  if (!expandedSubjects.value.has(subject.id)) {
    expandedSubjects.value.add(subject.id)
    await store.ensureMaterials(subject.id)
    expandedSubjects.value = new Set(expandedSubjects.value)
  }
}

function isSubjectSelected(subjectId: number): boolean {
  return props.selected?.subjectId === subjectId && props.selected?.folderId === null
}

/** Folder id selected within a given subject (null if none / other subject). */
function selectedFolderIdFor(subjectId: number): number | null {
  if (props.selected?.subjectId === subjectId) return props.selected.folderId
  return null
}

// --- Per-subject tree mutations (folder create/rename/delete + moves). ---
// `mutatingSubjectId` disables DnD/interactions for the subject being changed.
const mutatingSubjectId = ref<number | null>(null)
const mutationError = ref('')

function isBusy(subjectId: number): boolean {
  return mutatingSubjectId.value === subjectId
}

async function runMutation(subjectId: number, fn: () => Promise<void>) {
  mutatingSubjectId.value = subjectId
  mutationError.value = ''
  try {
    await fn()
  } catch (e) {
    if (e instanceof ApiError && e.status === 403) {
      mutationError.value = 'You do not have permission to modify this subject.'
    } else {
      mutationError.value = e instanceof Error ? e.message : 'Operation failed.'
    }
  } finally {
    mutatingSubjectId.value = null
  }
}

function onSelectFolder(subjectId: number, folderId: number) {
  emit('select-context', { subjectId, folderId })
}

function onOpenDocument(subjectId: number, doc: DocumentInfo) {
  emit('open-document', { subjectId, doc })
}

function onCreateFolder(subjectId: number, payload: { name: string; parentId: number | null }) {
  return runMutation(subjectId, () => store.createFolder(subjectId, payload.name, payload.parentId))
}

function onRenameFolder(subjectId: number, payload: { folderId: number; name: string }) {
  return runMutation(subjectId, () =>
    store.renameFolder(subjectId, payload.folderId, payload.name),
  )
}

// --- Folder delete confirm (styled modal; replaces window.confirm) ---
const folderToDelete = ref<{ subjectId: number; folderId: number; name: string } | null>(null)
const folderDeleteError = ref('')
const folderDeleting = ref(false)

function onDeleteFolder(subjectId: number, payload: { folderId: number }) {
  const mats = store.materialsFor(subjectId)
  const folder = mats.folders.find((f) => f.id === payload.folderId)
  folderDeleteError.value = ''
  folderToDelete.value = {
    subjectId,
    folderId: payload.folderId,
    name: folder?.name ?? 'this folder',
  }
}

async function confirmDeleteFolder() {
  const target = folderToDelete.value
  if (!target) return
  folderDeleting.value = true
  folderDeleteError.value = ''
  try {
    // If the deleted folder was the active context, fall back to the subject.
    if (
      props.selected?.subjectId === target.subjectId &&
      props.selected.folderId === target.folderId
    ) {
      emit('select-context', { subjectId: target.subjectId, folderId: null })
    }
    await store.deleteFolder(target.subjectId, target.folderId)
    folderToDelete.value = null
  } catch (e) {
    folderDeleteError.value =
      e instanceof ApiError && e.status === 403
        ? 'You do not have permission to modify this subject.'
        : e instanceof Error
          ? e.message
          : 'Failed to delete folder.'
  } finally {
    folderDeleting.value = false
  }
}

// --- Document retry (re-ingest a failed doc) ---
async function onRetryDocument(subjectId: number, documentId: number) {
  const treeRef = treeRefs.value[subjectId]
  treeRef?.setRetrying(documentId, true)
  try {
    await store.reingestDocument(subjectId, documentId)
  } catch (e) {
    mutationError.value =
      e instanceof ApiError && e.status === 409
        ? 'This document is already being processed.'
        : e instanceof Error
          ? e.message
          : 'Could not restart processing.'
  } finally {
    treeRef?.setRetrying(documentId, false)
  }
}

// --- Document delete (styled confirm + optimistic removal) ---
const docToDelete = ref<{ subjectId: number; documentId: number; filename: string } | null>(null)
const docDeleteError = ref('')
const docDeleting = ref(false)

function onDeleteDocument(subjectId: number, payload: { documentId: number; filename: string }) {
  docDeleteError.value = ''
  docToDelete.value = { subjectId, documentId: payload.documentId, filename: payload.filename }
}

async function confirmDeleteDocument() {
  const target = docToDelete.value
  if (!target) return
  docDeleting.value = true
  docDeleteError.value = ''
  try {
    // If the deleted doc is open in the viewer, close it.
    if (props.activeDocumentId === target.documentId) emit('close-document')
    await store.deleteDocument(target.subjectId, target.documentId)
    docToDelete.value = null
  } catch (e) {
    docDeleteError.value =
      e instanceof ApiError && e.status === 403
        ? 'You do not have permission to delete this document.'
        : e instanceof Error
          ? e.message
          : 'Failed to delete document.'
  } finally {
    docDeleting.value = false
  }
}

// --- Document "Move to…" (keyboard-accessible folder picker) ---
const docToMove = ref<{ subjectId: number; doc: DocumentInfo } | null>(null)
const docMoveError = ref('')
const docMoving = ref(false)

const moveFolders = computed(() =>
  docToMove.value ? store.materialsFor(docToMove.value.subjectId).folders : [],
)

function onMoveDocumentTo(subjectId: number, documentId: number) {
  const doc = store.materialsFor(subjectId).documents.find((d) => d.id === documentId)
  if (!doc) return
  docMoveError.value = ''
  docToMove.value = { subjectId, doc }
}

async function confirmMoveDocument(folderId: number | null) {
  const target = docToMove.value
  if (!target) return
  docMoving.value = true
  docMoveError.value = ''
  try {
    await store.moveDocument(target.subjectId, target.doc.id, folderId)
    docToMove.value = null
  } catch (e) {
    docMoveError.value =
      e instanceof ApiError && e.status === 400
        ? 'That destination is not valid for this document.'
        : e instanceof Error
          ? e.message
          : 'Failed to move document.'
  } finally {
    docMoving.value = false
  }
}

function onMoveDocument(
  subjectId: number,
  payload: { documentId: number; folderId: number | null },
) {
  return runMutation(subjectId, () =>
    store.moveDocument(subjectId, payload.documentId, payload.folderId),
  )
}

function onMoveFolder(subjectId: number, payload: { folderId: number; parentId: number | null }) {
  return runMutation(subjectId, () =>
    store.moveFolder(subjectId, payload.folderId, payload.parentId),
  )
}

function onUploadInto(subjectId: number, folderId: number | null) {
  emit('upload-into', { subjectId, folderId })
}

// Per-subject ref map so the toolbar "new folder" button can reach a subject's
// <MaterialTree>.createRootFolder(). Keyed by subject id.
const treeRefs = ref<Record<number, InstanceType<typeof MaterialTree> | null>>({})
function setTreeRef(subjectId: number, el: unknown) {
  treeRefs.value[subjectId] = (el as InstanceType<typeof MaterialTree>) ?? null
}
function createRootFolder(subjectId: number) {
  treeRefs.value[subjectId]?.createRootFolder()
}
</script>

<template>
  <div class="flex h-full flex-col">
    <!-- Panel header -->
    <div
      class="flex shrink-0 items-center justify-between gap-2 border-b border-line bg-canvas-soft/60 px-4 py-3"
    >
      <h3 class="flex min-w-0 items-center gap-2 text-sm font-semibold text-ink">
        <AppIcon name="layers" class="h-4 w-4 shrink-0 text-accent-soft" />
        <span class="truncate">Your subjects</span>
      </h3>
      <button
        type="button"
        class="btn-ghost shrink-0 px-3 py-1.5 text-xs"
        @click="emit('new-subject')"
      >
        <AppIcon name="plus" class="h-3.5 w-3.5" />
        New subject
      </button>
    </div>

    <!-- Mutation error (shared across subjects) -->
    <div
      v-if="mutationError"
      class="mx-3 mt-2.5 flex items-start gap-2 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-xs text-danger"
    >
      <AppIcon name="alert" class="mt-0.5 h-3.5 w-3.5 shrink-0" />
      <span class="min-w-0 flex-1">{{ mutationError }}</span>
      <button
        type="button"
        class="shrink-0 font-medium underline underline-offset-2"
        @click="mutationError = ''"
      >
        Dismiss
      </button>
    </div>

    <!-- Subjects list -->
    <div class="scroll-thin flex-1 overflow-y-auto px-2 py-2">
      <!-- Loading subjects -->
      <div v-if="store.subjectsLoading && store.subjects.length === 0" class="space-y-1.5 px-1 py-1">
        <div
          v-for="n in 4"
          :key="n"
          class="h-9 animate-pulse rounded-lg border border-line bg-surface/60"
        />
      </div>

      <!-- Subjects error -->
      <div
        v-else-if="store.subjectsError && store.subjects.length === 0"
        class="flex flex-col items-center px-6 py-10 text-center"
      >
        <AppIcon name="alert" class="h-6 w-6 text-danger" />
        <p class="mt-2 text-sm text-danger">{{ store.subjectsError }}</p>
      </div>

      <!-- Empty: no subjects yet -->
      <div
        v-else-if="store.subjects.length === 0"
        class="flex flex-col items-center px-6 py-12 text-center"
      >
        <span
          class="grid h-12 w-12 place-items-center rounded-xl border border-line bg-surface text-ink-muted"
        >
          <AppIcon name="book" class="h-6 w-6" />
        </span>
        <p class="mt-3 text-sm text-ink-muted">No subjects yet.</p>
        <button type="button" class="btn-primary mt-4 px-4 py-2 text-xs" @click="emit('new-subject')">
          <AppIcon name="plus" class="h-3.5 w-3.5" />
          Create a subject
        </button>
      </div>

      <ul v-else class="space-y-1">
        <li v-for="subject in store.subjects" :key="subject.id" class="select-none">
          <!-- ============ Subject row ============ -->
          <div
            class="group/subject relative flex items-center gap-1 rounded-lg pr-1 transition-colors"
            :class="
              isSubjectSelected(subject.id)
                ? 'bg-accent/15 ring-1 ring-inset ring-accent/40'
                : 'hover:bg-surface-soft'
            "
          >
            <!-- Expand / collapse caret -->
            <button
              type="button"
              class="grid h-7 w-5 shrink-0 place-items-center rounded text-ink-faint transition-colors hover:text-ink-soft"
              :aria-label="isSubjectExpanded(subject.id) ? 'Collapse subject' : 'Expand subject'"
              :aria-expanded="isSubjectExpanded(subject.id)"
              @click.stop="toggleSubject(subject.id)"
            >
              <AppIcon
                name="chevron"
                class="h-3.5 w-3.5 transition-transform"
                :class="isSubjectExpanded(subject.id) ? 'rotate-90' : ''"
              />
            </button>

            <!-- Subject label (click selects the whole subject as context) -->
            <button
              type="button"
              class="flex min-w-0 flex-1 items-center gap-2 py-1.5 text-left"
              :aria-pressed="isSubjectSelected(subject.id)"
              :title="`Use “${subject.name}” as the chat context`"
              @click="selectSubject(subject)"
            >
              <AppIcon name="book" class="h-4 w-4 shrink-0 text-accent-soft" />
              <span
                class="truncate text-sm font-semibold text-ink-soft group-hover/subject:text-ink"
                :class="isSubjectSelected(subject.id) ? '!text-ink' : ''"
              >
                {{ subject.name }}
              </span>
            </button>

            <!-- Row actions -->
            <div
              class="flex shrink-0 items-center gap-0.5 opacity-0 transition-opacity group-hover/subject:opacity-100 focus-within:opacity-100"
            >
              <button
                type="button"
                class="grid h-6 w-6 place-items-center rounded text-ink-faint transition-colors hover:bg-surface-hover hover:text-accent-soft"
                title="Upload PDF to this subject"
                aria-label="Upload PDF into this subject"
                @click.stop="onUploadInto(subject.id, null)"
              >
                <AppIcon name="upload" class="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                class="grid h-6 w-6 place-items-center rounded text-ink-faint transition-colors hover:bg-surface-hover hover:text-accent-soft"
                title="New folder"
                aria-label="Create a folder in this subject"
                @click.stop="
                  isSubjectExpanded(subject.id)
                    ? createRootFolder(subject.id)
                    : toggleSubject(subject.id).then(() => createRootFolder(subject.id))
                "
              >
                <AppIcon name="folder-plus" class="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          <!-- ============ Subject body (lazy-loaded materials) ============ -->
          <div v-show="isSubjectExpanded(subject.id)" class="mt-0.5 pl-5">
            <!-- Loading the subject's materials -->
            <div
              v-if="store.materialsFor(subject.id).loading && !store.materialsFor(subject.id).loaded"
              class="flex items-center gap-2 px-2 py-3 text-xs text-ink-muted"
            >
              <AppIcon name="spinner" class="h-3.5 w-3.5 animate-spin text-accent-soft" />
              Loading materials…
            </div>

            <template v-else>
              <!-- Partial-load error for this subject -->
              <div
                v-if="store.materialsFor(subject.id).error"
                class="mx-1 mb-1.5 flex items-start gap-2 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-xs text-danger"
              >
                <AppIcon name="alert" class="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span class="min-w-0 flex-1">{{ store.materialsFor(subject.id).error }}</span>
                <button
                  type="button"
                  class="shrink-0 font-medium underline underline-offset-2"
                  @click="store.refreshMaterials(subject.id)"
                >
                  Retry
                </button>
              </div>

              <MaterialTree
                :ref="(el) => setTreeRef(subject.id, el)"
                :folders="store.materialsFor(subject.id).folders"
                :documents="store.materialsFor(subject.id).documents"
                :active-document-id="activeDocumentId"
                :selected-folder-id="selectedFolderIdFor(subject.id)"
                :busy="isBusy(subject.id)"
                @open-document="(doc) => onOpenDocument(subject.id, doc)"
                @select-folder="(folderId) => onSelectFolder(subject.id, folderId)"
                @move-document="(p) => onMoveDocument(subject.id, p)"
                @move-folder="(p) => onMoveFolder(subject.id, p)"
                @create-folder="(p) => onCreateFolder(subject.id, p)"
                @rename-folder="(p) => onRenameFolder(subject.id, p)"
                @delete-folder="(p) => onDeleteFolder(subject.id, p)"
                @upload-into="(folderId) => onUploadInto(subject.id, folderId)"
                @retry-document="(id) => onRetryDocument(subject.id, id)"
                @delete-document="(p) => onDeleteDocument(subject.id, p)"
                @move-document-to="(id) => onMoveDocumentTo(subject.id, id)"
              />
            </template>
          </div>
        </li>
      </ul>
    </div>

    <!-- Folder delete confirm (replaces window.confirm) -->
    <ConfirmModal
      v-if="folderToDelete"
      :title="`Delete folder “${folderToDelete.name}”?`"
      message="Its documents and subfolders will be moved up to the parent, not deleted."
      confirm-label="Delete folder"
      danger
      :loading="folderDeleting"
      :error="folderDeleteError"
      @confirm="confirmDeleteFolder"
      @cancel="folderToDelete = null"
    />

    <!-- Document delete confirm -->
    <ConfirmModal
      v-if="docToDelete"
      :title="`Delete “${docToDelete.filename}”?`"
      message="This permanently removes the document and everything indexed from it. This cannot be undone."
      confirm-label="Delete document"
      danger
      :loading="docDeleting"
      :error="docDeleteError"
      @confirm="confirmDeleteDocument"
      @cancel="docToDelete = null"
    />

    <!-- Document "Move to…" folder picker -->
    <MoveDocumentModal
      v-if="docToMove"
      :document="docToMove.doc"
      :folders="moveFolders"
      :moving="docMoving"
      :error="docMoveError"
      @confirm="confirmMoveDocument"
      @cancel="docToMove = null"
    />
  </div>
</template>
