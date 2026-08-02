<script setup lang="ts">
/**
 * MaterialsTab — the LEFT pane of the Space workbench (06-space-workbench §3).
 *
 * A pane header ("Materials" + count + filter + upload) over the folder tree
 * built from the space's flat folders + documents (via the shared, pure
 * `buildTree` helper) with per-document attribution + ingestion status.
 *
 * The filter is purely client-side (no endpoint): while a query is present the
 * tree collapses into a flat list of matching filenames, which is both cheaper
 * and easier to scan than a half-pruned tree.
 *
 * All data comes from the materials store (owned by SpacePage, which called
 * `ensureMaterials`); this component is presentational and bubbles intent
 * (select / move / delete / re-ingest / upload) upward.
 */
import { computed, reactive, ref, watch } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import DocumentRow from './DocumentRow.vue'
import SpaceTreeNode, { type SpaceTreeCtx } from './SpaceTreeNode.vue'
import { buildTree } from '@/components/chat/materialTree'
import type { DocumentInfo, Folder } from '@/types'

const props = withDefaults(
  defineProps<{
    /**
     * Which space these materials belong to. Required so the expansion state can
     * reset on a space→space navigation (see the watcher below) — SpacePage
     * re-resolves in place rather than remounting.
     */
    subjectId: number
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
    /** The space is public — the only case where `is_global` means anything. */
    subjectIsGlobal?: boolean
    /** The caller owns the space (may re-scope anyone's document). */
    isSpaceOwner?: boolean
    /** The caller's user id (may re-scope their OWN documents). */
    currentUserId?: number | null
  }>(),
  {
    loading: false,
    loaded: false,
    activeDocumentId: null,
    canManage: false,
    retryingIds: () => new Set<number>(),
    subjectIsGlobal: false,
    isSpaceOwner: false,
    currentUserId: null,
  },
)

const emit = defineEmits<{
  (e: 'select', doc: DocumentInfo): void
  (e: 'move', doc: DocumentInfo): void
  (e: 'delete', doc: DocumentInfo): void
  (e: 'reingest', doc: DocumentInfo): void
  (e: 'toggle-visibility', doc: DocumentInfo): void
  (e: 'upload'): void
}>()

/**
 * Exactly the actors `PATCH /documents/{id}` accepts for an `is_global` change
 * (ORCHESTRATOR C2): the document's owner or the space's owner, and only in a
 * public space. Rendering the toggle for anyone else would just produce a 403.
 */
function canToggleVisibility(doc: DocumentInfo): boolean {
  if (!props.subjectIsGlobal) return false
  return props.isSpaceOwner || (props.currentUserId != null && doc.owner_id === props.currentUserId)
}

// --- Client-side filename filter -------------------------------------------
const query = ref('')
const trimmedQuery = computed(() => query.value.trim().toLowerCase())
const filtering = computed(() => trimmedQuery.value.length > 0)
const matches = computed(() =>
  filtering.value
    ? props.documents.filter((d) => d.filename.toLowerCase().includes(trimmedQuery.value))
    : [],
)

const tree = computed(() => buildTree(props.folders, props.documents))
const isEmpty = computed(
  () => tree.value.rootFolders.length === 0 && tree.value.rootDocuments.length === 0,
)

// --- Expansion state --------------------------------------------------------
// Auto-expand every folder the FIRST time we see it, then respect manual
// toggles. `seenFolderIds` is what makes "first time" meaningful: a folder the
// user collapsed is already seen, so a materials refresh never re-opens it.
//
// This used to be a bare `didInitExpand` latch that was never reset, and the
// component is not remounted between spaces (SpacePage re-resolves in place) —
// so opening space A then navigating to space B left every folder in B closed
// while `expanded` still held A's ids. That is what made the user click a folder
// and then the document (fixes-v5 #3b). Keying on `subjectId` fixes it here;
// SpacePage additionally keys the component for a belt-and-braces remount.
const expanded = reactive(new Set<number>())
const seenFolderIds = new Set<number>()
let expansionSubjectId: number | null = null
watch(
  [() => props.subjectId, () => props.folders],
  ([subjectId, folders]) => {
    if (expansionSubjectId !== subjectId) {
      expanded.clear()
      seenFolderIds.clear()
      expansionSubjectId = subjectId
    }
    for (const f of folders) {
      if (seenFolderIds.has(f.id)) continue
      seenFolderIds.add(f.id)
      expanded.add(f.id)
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
  canToggleVisibility,
  toggle(id: number) {
    if (expanded.has(id)) expanded.delete(id)
    else expanded.add(id)
  },
  select: (doc) => emit('select', doc),
  move: (doc) => emit('move', doc),
  remove: (doc) => emit('delete', doc),
  reingest: (doc) => emit('reingest', doc),
  toggleVisibility: (doc) => emit('toggle-visibility', doc),
}
</script>

<template>
  <div class="flex h-full min-h-0 flex-col bg-surface">
    <!-- Pane header: label + filter + upload -->
    <div class="flex shrink-0 items-center gap-2 border-b border-line px-2.5 py-2">
      <span class="shrink-0 text-[0.7rem] font-semibold uppercase tracking-wide text-ink-muted">
        Materials
      </span>

      <div class="relative ml-auto min-w-0 flex-1">
        <AppIcon
          name="search"
          class="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-faint"
        />
        <input
          v-model="query"
          type="search"
          placeholder="Filter materials…"
          aria-label="Filter materials by filename"
          class="w-full rounded-xl2 border border-line bg-surface-soft py-1.5 pl-8 pr-2.5 text-sm text-ink placeholder:text-ink-faint transition-colors hover:border-line-strong focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/25"
        />
      </div>

      <button
        v-if="canManage"
        type="button"
        class="btn-ghost shrink-0 px-2 py-1.5 text-sm"
        title="Upload material"
        aria-label="Upload material"
        @click="emit('upload')"
      >
        <AppIcon name="plus" class="h-4 w-4" />
      </button>
    </div>

    <!-- Loading skeletons (first fetch) -->
    <div v-if="loading && !loaded" class="space-y-2 p-3">
      <div v-for="n in 4" :key="n" class="skeleton h-11 rounded-lg" />
    </div>

    <!-- Filter results (flat) -->
    <div v-else-if="filtering" class="scroll-thin min-h-0 flex-1 overflow-y-auto px-2 py-2">
      <p class="px-1 pb-1.5 text-xs text-ink-faint">
        {{ matches.length }} match{{ matches.length === 1 ? '' : 'es' }}
      </p>
      <p v-if="matches.length === 0" class="px-1 py-6 text-center text-sm text-ink-muted">
        No material matches “{{ query.trim() }}”.
      </p>
      <ul v-else class="space-y-0.5">
        <li v-for="doc in matches" :key="`m-${doc.id}`" class="pl-1">
          <DocumentRow
            :doc="doc"
            :active="activeDocumentId === doc.id"
            :can-manage="canManage"
            :retrying="retryingIds.has(doc.id)"
            :can-toggle-visibility="canToggleVisibility(doc)"
            @select="emit('select', doc)"
            @move="emit('move', doc)"
            @delete="emit('delete', doc)"
            @reingest="emit('reingest', doc)"
            @toggle-visibility="emit('toggle-visibility', doc)"
          />
        </li>
      </ul>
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
    <div v-else class="scroll-thin min-h-0 flex-1 overflow-y-auto px-2 py-2">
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
            :can-toggle-visibility="canToggleVisibility(doc)"
            @select="emit('select', doc)"
            @move="emit('move', doc)"
            @delete="emit('delete', doc)"
            @reingest="emit('reingest', doc)"
            @toggle-visibility="emit('toggle-visibility', doc)"
          />
        </li>
      </ul>
    </div>
  </div>
</template>
