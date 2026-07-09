<script setup lang="ts">
/**
 * MaterialsTab — the "Materials" pane of the Space page (PRODUCT §4.8). Builds a
 * folder tree from the space's flat folders + documents (via the shared, pure
 * `buildTree` helper) and renders it with per-document attribution + status.
 *
 * All data comes from the materials store (owned by the parent SpacePage, which
 * called `ensureMaterials`); this component is presentational and bubbles intent
 * (select / move / delete / re-ingest / upload) upward.
 */
import { computed, reactive, watch } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import DocumentRow from './DocumentRow.vue'
import SpaceTreeNode, { type SpaceTreeCtx } from './SpaceTreeNode.vue'
import { buildTree } from '@/components/chat/materialTree'
import type { DocumentInfo, Folder } from '@/types'

const props = withDefaults(
  defineProps<{
    documents: DocumentInfo[]
    folders: Folder[]
    /** True during the first materials fetch (drives skeletons). */
    loading?: boolean
    /** Once a fetch has completed at least once (empty state vs skeletons). */
    loaded?: boolean
    activeDocumentId?: number | null
    /** Whether the caller may upload / manage documents (owner or member). */
    canManage?: boolean
    /** Ids whose re-ingest is currently in flight. */
    retryingIds?: Set<number>
  }>(),
  {
    loading: false,
    loaded: false,
    activeDocumentId: null,
    canManage: false,
    retryingIds: () => new Set<number>(),
  },
)

const emit = defineEmits<{
  (e: 'select', doc: DocumentInfo): void
  (e: 'move', doc: DocumentInfo): void
  (e: 'delete', doc: DocumentInfo): void
  (e: 'reingest', doc: DocumentInfo): void
  (e: 'upload'): void
}>()

const tree = computed(() => buildTree(props.folders, props.documents))
const isEmpty = computed(
  () => tree.value.rootFolders.length === 0 && tree.value.rootDocuments.length === 0,
)

// Expansion state: expand every folder the first time a non-empty list arrives,
// then respect manual toggles.
const expanded = reactive(new Set<number>())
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

// The single context object handed down through the recursive tree. Reactive
// reads are exposed as getters so templates keep tracking them.
const ctx: SpaceTreeCtx = {
  expanded,
  get activeDocumentId() {
    return props.activeDocumentId ?? null
  },
  get canManage() {
    return props.canManage
  },
  get retryingIds() {
    return props.retryingIds
  },
  toggle(id: number) {
    if (expanded.has(id)) expanded.delete(id)
    else expanded.add(id)
  },
  select: (doc) => emit('select', doc),
  move: (doc) => emit('move', doc),
  remove: (doc) => emit('delete', doc),
  reingest: (doc) => emit('reingest', doc),
}
</script>

<template>
  <div class="flex h-full flex-col">
    <!-- Loading skeletons (first fetch) -->
    <div v-if="loading && !loaded" class="space-y-2 p-3">
      <div v-for="n in 4" :key="n" class="skeleton h-11 rounded-lg" />
    </div>

    <!-- Empty state -->
    <div
      v-else-if="isEmpty"
      class="flex flex-1 flex-col items-center justify-center px-6 py-10 text-center"
    >
      <span class="grid h-12 w-12 place-items-center rounded-xl2 bg-accent/12 text-accent-ink">
        <AppIcon name="document" class="h-6 w-6" />
      </span>
      <p class="mt-3 font-display text-lg font-medium text-ink">No materials yet</p>
      <p class="mt-1 max-w-xs text-sm text-ink-muted">
        {{
          canManage
            ? 'Upload lecture notes, PDFs, slides or images to start chatting and studying.'
            : 'This space has no shared materials yet.'
        }}
      </p>
      <button
        v-if="canManage"
        type="button"
        class="btn-primary mt-4 px-4 py-2.5 text-sm"
        @click="emit('upload')"
      >
        <AppIcon name="upload" class="h-4 w-4" />
        Upload material
      </button>
    </div>

    <!-- Tree -->
    <div v-else class="scroll-thin flex-1 overflow-y-auto px-2 py-2">
      <ul class="space-y-0.5">
        <SpaceTreeNode
          v-for="folder in tree.rootFolders"
          :key="`f-${folder.id}`"
          :node="folder"
          :depth="0"
          :ctx="ctx"
        />
        <li v-for="doc in tree.rootDocuments" :key="`d-${doc.id}`" class="pl-1">
          <DocumentRow
            :doc="doc"
            :active="activeDocumentId === doc.id"
            :can-manage="canManage"
            :retrying="retryingIds.has(doc.id)"
            @select="emit('select', doc)"
            @move="emit('move', doc)"
            @delete="emit('delete', doc)"
            @reingest="emit('reingest', doc)"
          />
        </li>
      </ul>
    </div>
  </div>
</template>
