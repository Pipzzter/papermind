<script setup lang="ts">
/**
 * SpaceTreeNode — one folder node in the Space page's Materials tree. Renders a
 * collapsible folder row and, when expanded, its child folders (recursively) and
 * its documents (as <DocumentRow>). Folders are display-only here (expand /
 * collapse); document management lives on each row. State + callbacks flow
 * through a single `SpaceTreeCtx` object passed down unchanged through recursion.
 *
 * This is a Space-page-local tree renderer (it does NOT reuse the chat tree's
 * <MaterialTreeNode>, which Session 5 edits for chat attribution — keeping them
 * separate avoids a merge conflict). It still consumes the shared, pure
 * `buildTree` helper for structure.
 */
import { computed } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import DocumentRow from './DocumentRow.vue'
import type { TreeFolderNode } from '@/components/chat/materialTree'
import type { DocumentInfo } from '@/types'

/** Reactive state + callbacks every tree node needs (mirrors the chat ctx idea). */
export interface SpaceTreeCtx {
  expanded: Set<number>
  activeDocumentId: number | null
  canManage: boolean
  retryingIds: Set<number>
  /** Per-document: may the caller flip `is_global`? (ORCHESTRATOR C2 actors.) */
  canToggleVisibility(doc: DocumentInfo): boolean
  toggle(id: number): void
  select(doc: DocumentInfo): void
  move(doc: DocumentInfo): void
  remove(doc: DocumentInfo): void
  reingest(doc: DocumentInfo): void
  toggleVisibility(doc: DocumentInfo): void
}

const INDENT_REM = 1.05

const props = defineProps<{
  node: TreeFolderNode
  depth: number
  ctx: SpaceTreeCtx
}>()

const isExpanded = computed(() => props.ctx.expanded.has(props.node.id))
const childCount = computed(() => props.node.folders.length + props.node.documents.length)
const rowIndent = computed(() => ({ paddingLeft: `${props.depth * INDENT_REM + 0.25}rem` }))
const childIndent = computed(() => ({ paddingLeft: `${(props.depth + 1) * INDENT_REM + 0.25}rem` }))
</script>

<template>
  <li class="select-none">
    <!-- Folder row (click toggles expand) -->
    <div
      class="group/folder flex items-center gap-1 rounded-lg pr-1 transition-colors hover:bg-surface-soft"
      :style="rowIndent"
    >
      <button
        type="button"
        class="flex min-w-0 flex-1 items-center gap-2 py-1.5 text-left"
        :aria-expanded="isExpanded"
        @click="ctx.toggle(node.id)"
      >
        <AppIcon
          name="chevron"
          class="h-3.5 w-3.5 shrink-0 text-ink-faint transition-transform"
          :class="isExpanded ? 'rotate-90' : ''"
        />
        <AppIcon
          :name="isExpanded ? 'folder-open' : 'folder'"
          class="h-4 w-4 shrink-0 text-accent-soft"
        />
        <span class="truncate text-sm font-medium text-ink-soft group-hover/folder:text-ink">
          {{ node.name }}
        </span>
        <span v-if="childCount > 0" class="shrink-0 text-xs text-ink-faint">{{ childCount }}</span>
      </button>
    </div>

    <!-- Children: subfolders (recursive) then documents -->
    <ul v-show="isExpanded" class="space-y-0.5">
      <SpaceTreeNode
        v-for="child in node.folders"
        :key="`f-${child.id}`"
        :node="child"
        :depth="depth + 1"
        :ctx="ctx"
      />
      <li
        v-for="doc in node.documents"
        :key="`d-${doc.id}`"
        :style="childIndent"
      >
        <DocumentRow
          :doc="doc"
          :active="ctx.activeDocumentId === doc.id"
          :can-manage="ctx.canManage"
          :retrying="ctx.retryingIds.has(doc.id)"
          :can-toggle-visibility="ctx.canToggleVisibility(doc)"
          @select="ctx.select(doc)"
          @move="ctx.move(doc)"
          @delete="ctx.remove(doc)"
          @reingest="ctx.reingest(doc)"
          @toggle-visibility="ctx.toggleVisibility(doc)"
        />
      </li>
    </ul>
  </li>
</template>
