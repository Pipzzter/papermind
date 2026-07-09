<script setup lang="ts">
/**
 * One node in the materials folder tree. Renders recursively: a folder row with
 * its child folders + documents, or a leaf document row. All drag-and-drop and
 * action handling is delegated upward to <MaterialTree> via the shared `ctx`
 * object (so DnD state is centralised and descendant checks live in one place).
 */
import { computed, ref, nextTick, watch } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import UserChip from '@/components/ui/UserChip.vue'
import DocumentStatusChip from './DocumentStatusChip.vue'
import type { TreeFolderNode, TreeContext } from './materialTree'

// Indentation rem per depth level (kept in sync between rows + child input).
const INDENT_REM = 1.05

const props = defineProps<{
  node: TreeFolderNode
  /** Nesting depth (root folders = 0). Drives indentation. */
  depth: number
  ctx: TreeContext
}>()

const renameInput = ref<HTMLInputElement | null>(null)
const renameValue = ref('')

// Inline "new subfolder" input (shown when this node is the creation target).
const createInput = ref<HTMLInputElement | null>(null)
const createValue = ref('')

const isExpanded = computed(() => props.ctx.expanded.has(props.node.id))
const isRenaming = computed(() => props.ctx.renamingId === props.node.id)
const isCreatingChild = computed(() => props.ctx.creatingUnderId === props.node.id)
const isDropTarget = computed(() => props.ctx.dropTargetFolderId === props.node.id)
/** This folder is the currently-selected chat context. */
const isSelected = computed(() => props.ctx.selectedFolderId === props.node.id)
/** A folder being dragged should look "lifted"; its invalid drop targets dim. */
const isDragSource = computed(
  () => props.ctx.dragKind === 'folder' && props.ctx.dragFolderId === props.node.id,
)

// Indentation: each level adds padding. Caret occupies a fixed slot so folder
// and document rows align regardless of whether children exist.
const indentStyle = computed(() => ({ paddingLeft: `${props.depth * INDENT_REM + 0.25}rem` }))
const childIndentStyle = computed(() => ({
  paddingLeft: `${(props.depth + 1) * INDENT_REM + 0.25}rem`,
}))

const childCount = computed(() => props.node.folders.length + props.node.documents.length)

function toggle() {
  props.ctx.toggleFolder(props.node.id)
}

/**
 * Clicking a folder label selects it as the active chat context. Also expand it
 * (if collapsed) so its contents are revealed — selecting a folder you can't
 * see would be confusing. Never collapse on select.
 */
function selectFolder() {
  props.ctx.selectFolder(props.node.id)
  if (!isExpanded.value) props.ctx.toggleFolder(props.node.id)
}

// --- Rename: focus the input when entering rename mode ---
watch(isRenaming, async (active) => {
  if (active) {
    renameValue.value = props.node.name
    await nextTick()
    renameInput.value?.focus()
    renameInput.value?.select()
  }
})

function commitRename() {
  const name = renameValue.value.trim()
  if (name && name !== props.node.name) {
    props.ctx.renameFolder(props.node.id, name)
  } else {
    props.ctx.cancelRename()
  }
}

// --- New subfolder: focus the input when this node becomes the create target ---
watch(isCreatingChild, async (active) => {
  if (active) {
    createValue.value = ''
    await nextTick()
    createInput.value?.focus()
  }
})

function commitCreate() {
  props.ctx.submitCreateFolder(createValue.value.trim())
}

// --- Drag/drop for the folder row itself ---
function onFolderDragStart(e: DragEvent) {
  props.ctx.startFolderDrag(props.node.id, e)
}
function onFolderDragEnd() {
  props.ctx.endDrag()
}
function onFolderDragOver(e: DragEvent) {
  props.ctx.onFolderDragOver(props.node.id, e)
}
function onFolderDragLeave(e: DragEvent) {
  props.ctx.onFolderDragLeave(props.node.id, e)
}
function onFolderDrop(e: DragEvent) {
  props.ctx.onDropOnFolder(props.node.id, e)
}

// --- Drag/drop for document leaf rows ---
// A document row is a leaf, but dropping ON it means "drop into this document's
// parent folder" (this node). Previously the row reused the folder-row's
// dragover/dragleave/drop handlers directly; because the row and the folder row
// are SEPARATE sibling elements targeting the SAME folder id, moving the pointer
// between them fired leave->over cycles that made the folder highlight flicker.
// We now handle the row explicitly: set this folder as the drop target on
// enter/over, and only CLEAR on leave when the pointer left this row for
// something outside this folder's subtree — the folder row's own leave handler
// still covers the rest.
function onDocDragStart(docId: number, e: DragEvent) {
  props.ctx.startDocumentDrag(docId, e)
}
function onDocRowDragOver(e: DragEvent) {
  props.ctx.onFolderDragOver(props.node.id, e)
}
function onDocRowDrop(e: DragEvent) {
  props.ctx.onDropOnFolder(props.node.id, e)
}
</script>

<template>
  <li class="select-none">
    <!-- ============ Folder row ============ -->
    <div
      class="group/folder relative flex items-center gap-1 rounded-lg pr-1 transition-colors"
      :class="[
        isDropTarget
          ? 'bg-accent/15 ring-1 ring-inset ring-accent/60'
          : isSelected
            ? 'bg-accent/15 ring-1 ring-inset ring-accent/40'
            : 'hover:bg-surface-soft',
        isDragSource ? 'opacity-50' : '',
      ]"
      :style="indentStyle"
      draggable="true"
      @dragstart.stop="onFolderDragStart"
      @dragend="onFolderDragEnd"
      @dragover.stop="onFolderDragOver"
      @dragleave.stop="onFolderDragLeave"
      @drop.stop="onFolderDrop"
    >
      <!-- Expand / collapse caret -->
      <button
        type="button"
        class="grid h-6 w-5 shrink-0 place-items-center rounded text-ink-faint transition-colors hover:text-ink-soft"
        :aria-label="isExpanded ? 'Collapse folder' : 'Expand folder'"
        :aria-expanded="isExpanded"
        @click.stop="toggle"
      >
        <AppIcon
          name="chevron"
          class="h-3.5 w-3.5 transition-transform"
          :class="isExpanded ? 'rotate-90' : ''"
        />
      </button>

      <!-- Folder label (click selects as chat context + expands) -->
      <button
        v-if="!isRenaming"
        type="button"
        class="flex min-w-0 flex-1 items-center gap-2 py-1.5 text-left"
        :aria-pressed="isSelected"
        :title="`Use “${node.name}” as the chat context`"
        @click="selectFolder"
        @dblclick.stop="ctx.startRename(node.id)"
      >
        <AppIcon
          :name="isExpanded ? 'folder-open' : 'folder'"
          class="h-4 w-4 shrink-0 text-accent-soft"
        />
        <span
          class="truncate text-sm font-medium text-ink-soft group-hover/folder:text-ink"
          :class="isSelected ? '!text-ink' : ''"
        >
          {{ node.name }}
        </span>
        <span v-if="childCount > 0" class="shrink-0 text-xs text-ink-faint">{{ childCount }}</span>
      </button>

      <!-- Inline rename field -->
      <form
        v-else
        class="flex min-w-0 flex-1 items-center gap-2 py-1"
        @submit.prevent="commitRename"
      >
        <AppIcon name="folder" class="h-4 w-4 shrink-0 text-accent-soft" />
        <input
          ref="renameInput"
          v-model="renameValue"
          type="text"
          class="min-w-0 flex-1 rounded-md border border-accent/50 bg-surface px-2 py-1 text-sm text-ink focus:outline-none"
          @keydown.esc.prevent="ctx.cancelRename()"
          @blur="commitRename"
          @click.stop
        />
      </form>

      <!-- Row actions (reveal on hover) -->
      <div
        v-if="!isRenaming"
        class="flex shrink-0 items-center gap-0.5 opacity-0 transition-opacity group-hover/folder:opacity-100 focus-within:opacity-100"
      >
        <button
          type="button"
          class="grid h-6 w-6 place-items-center rounded text-ink-faint transition-colors hover:bg-surface-hover hover:text-accent-soft"
          title="Upload PDF here"
          aria-label="Upload PDF into this folder"
          @click.stop="ctx.uploadInto(node.id)"
        >
          <AppIcon name="upload" class="h-3.5 w-3.5" />
        </button>
        <button
          type="button"
          class="grid h-6 w-6 place-items-center rounded text-ink-faint transition-colors hover:bg-surface-hover hover:text-accent-soft"
          title="New subfolder"
          aria-label="Create a subfolder"
          @click.stop="ctx.createFolderUnder(node.id)"
        >
          <AppIcon name="folder-plus" class="h-3.5 w-3.5" />
        </button>
        <button
          type="button"
          class="grid h-6 w-6 place-items-center rounded text-ink-faint transition-colors hover:bg-surface-hover hover:text-accent-soft"
          title="Rename folder"
          aria-label="Rename folder"
          @click.stop="ctx.startRename(node.id)"
        >
          <AppIcon name="edit" class="h-3.5 w-3.5" />
        </button>
        <button
          type="button"
          class="grid h-6 w-6 place-items-center rounded text-ink-faint transition-colors hover:bg-surface-hover hover:text-danger"
          title="Delete folder"
          aria-label="Delete folder"
          @click.stop="ctx.deleteFolder(node.id, node.name)"
        >
          <AppIcon name="trash" class="h-3.5 w-3.5" />
        </button>
      </div>
    </div>

    <!-- ============ Children (folders then documents) ============ -->
    <ul v-show="isExpanded" class="space-y-0.5">
      <!-- Inline new-subfolder input -->
      <li
        v-if="isCreatingChild"
        class="flex items-center gap-2 rounded-lg pr-1"
        :style="childIndentStyle"
      >
        <AppIcon name="folder" class="h-4 w-4 shrink-0 text-accent-soft" />
        <form class="flex min-w-0 flex-1 items-center py-1" @submit.prevent="commitCreate">
          <input
            ref="createInput"
            v-model="createValue"
            type="text"
            placeholder="New folder name…"
            class="min-w-0 flex-1 rounded-md border border-accent/50 bg-surface px-2 py-1 text-sm text-ink placeholder:text-ink-faint focus:outline-none"
            @keydown.esc.prevent="ctx.cancelCreateFolder()"
            @blur="commitCreate"
          />
        </form>
      </li>

      <MaterialTreeNode
        v-for="child in node.folders"
        :key="`f-${child.id}`"
        :node="child"
        :depth="depth + 1"
        :ctx="ctx"
      />

      <li
        v-for="doc in node.documents"
        :key="`d-${doc.id}`"
        class="group/doc relative flex items-center gap-2 rounded-lg pr-1 transition-colors"
        :class="
          ctx.activeDocumentId === doc.id
            ? 'bg-accent/15 ring-1 ring-inset ring-accent/40'
            : 'hover:bg-surface-soft'
        "
        :style="childIndentStyle"
        draggable="true"
        @dragstart.stop="onDocDragStart(doc.id, $event)"
        @dragend="ctx.endDrag()"
        @dragover.stop="onDocRowDragOver"
        @dragleave.stop="onFolderDragLeave"
        @drop.stop="onDocRowDrop"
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
                ctx.activeDocumentId === doc.id ? '!text-ink' : '',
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
  </li>
</template>
