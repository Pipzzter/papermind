<script setup lang="ts">
/**
 * Scope picker: choose whether a study artifact is generated from the whole
 * space, a single folder (recursive), or a single document. Emits a
 * `StudyScope` via v-model:scope, and only offers documents that have finished
 * ingesting (status completed) since only those have chunks.
 *
 * Folders + documents come from the `materials` store when it already holds
 * them for this subject — `GenerateModal` is `v-if="open"`, so the picker
 * remounts on every open and used to re-fetch both lists each time even though
 * the workbench had just loaded them (fixes-v5 §05.4). The store is READ-ONLY
 * here; we fall back to a direct fetch only when its cache is cold, and keep
 * that result in local refs rather than writing it back.
 *
 * The picker has no "which space" concern — the space is the workbench you are
 * in. When a material is open in the workbench, `defaultDocumentId` seeds the
 * scope to that document ("study this doc"); `defaultFolderId` does the same
 * for an open folder. The user can still widen either.
 */
import { ref, watch, computed } from 'vue'
import { foldersApi, documentsApi } from '@/api/services'
import { useMaterialsStore } from '@/stores/materials'
import type { Folder, DocumentInfo, StudyScope } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'

const props = withDefaults(
  defineProps<{
    subjectId: number
    scope: StudyScope
    /** Preselect this document (the material open in the workbench). */
    defaultDocumentId?: number | null
    /** Preselect this folder, when no document is open. */
    defaultFolderId?: number | null
  }>(),
  { defaultDocumentId: null, defaultFolderId: null },
)
const emit = defineEmits<{ 'update:scope': [value: StudyScope] }>()

type ScopeKind = 'subject' | 'folder' | 'document'

const materials = useMaterialsStore()

const kind = ref<ScopeKind>('subject')
/** Only populated when the materials cache is cold for this subject. */
const fetchedFolders = ref<Folder[]>([])
const fetchedDocuments = ref<DocumentInfo[]>([])
const loading = ref(false)
const error = ref('')

/** The materials store's entry for this subject — a frozen empty until loaded. */
const cached = computed(() => materials.materialsFor(props.subjectId))
const folders = computed(() => (cached.value.loaded ? cached.value.folders : fetchedFolders.value))
const documents = computed(() =>
  cached.value.loaded ? cached.value.documents : fetchedDocuments.value,
)

// The document status field isn't in the base DocumentInfo type, so read it
// loosely — the API includes it for tree status chips.
function docStatus(doc: DocumentInfo): string {
  return (doc as unknown as { status?: string }).status ?? 'completed'
}

const readyDocuments = computed(() => documents.value.filter((d) => docStatus(d) === 'completed'))

/** Fetch only when the materials store has nothing for this subject. */
async function load() {
  if (cached.value.loaded) {
    loading.value = false
    error.value = ''
    return
  }
  loading.value = true
  error.value = ''
  try {
    const [f, d] = await Promise.all([
      foldersApi.listBySubject(props.subjectId),
      documentsApi.listBySubject(props.subjectId),
    ])
    fetchedFolders.value = f.folders
    fetchedDocuments.value = d.documents
  } catch {
    error.value = 'Could not load folders/documents for this space.'
  } finally {
    loading.value = false
  }
}

const selectedFolderId = ref<number | null>(null)
const selectedDocumentId = ref<number | null>(null)

watch(
  () => [props.subjectId, props.defaultDocumentId, props.defaultFolderId] as const,
  ([, docId, folderId]) => {
    selectedDocumentId.value = docId ?? null
    selectedFolderId.value = docId != null ? null : (folderId ?? null)
    kind.value = docId != null ? 'document' : selectedFolderId.value != null ? 'folder' : 'subject'
    emitScope()
    load()
  },
  { immediate: true },
)

function emitScope() {
  const next: StudyScope = { subject_id: props.subjectId }
  if (kind.value === 'folder' && selectedFolderId.value != null) {
    next.folder_id = selectedFolderId.value
  } else if (kind.value === 'document' && selectedDocumentId.value != null) {
    next.document_id = selectedDocumentId.value
  }
  emit('update:scope', next)
}

watch([kind, selectedFolderId, selectedDocumentId], emitScope)

// Indent folders by depth for a simple tree-in-a-select.
const folderOptions = computed(() => {
  const byParent = new Map<number | null, Folder[]>()
  for (const f of folders.value) {
    const list = byParent.get(f.parent_id) ?? []
    list.push(f)
    byParent.set(f.parent_id, list)
  }
  const out: { id: number; label: string }[] = []
  const walk = (parentId: number | null, depth: number) => {
    for (const f of (byParent.get(parentId) ?? []).sort((a, b) => a.name.localeCompare(b.name))) {
      out.push({ id: f.id, label: `${'  '.repeat(depth)}${f.name}` })
      walk(f.id, depth + 1)
    }
  }
  walk(null, 0)
  return out
})
</script>

<template>
  <div class="space-y-3">
    <div>
      <label class="mb-1.5 block text-xs font-medium text-ink-muted">Generate from</label>
      <div class="flex flex-wrap gap-2">
        <button
          v-for="opt in ['subject', 'folder', 'document'] as ScopeKind[]"
          :key="opt"
          type="button"
          class="rounded-xl border px-3 py-1.5 text-sm font-medium capitalize transition-colors"
          :class="
            kind === opt
              ? 'border-accent/40 bg-accent/10 text-accent-ink'
              : 'border-line bg-surface-soft text-ink-muted hover:text-ink'
          "
          @click="kind = opt"
        >
          {{ opt === 'subject' ? 'Whole space' : opt }}
        </button>
      </div>
    </div>

    <p v-if="loading" class="flex items-center gap-2 text-sm text-ink-muted">
      <AppIcon name="spinner" class="h-4 w-4 animate-spin" /> Loading materials…
    </p>
    <p v-else-if="error" class="text-sm text-danger">{{ error }}</p>

    <template v-else>
      <div v-if="kind === 'folder'">
        <div class="relative">
          <select
            v-model.number="selectedFolderId"
            class="w-full appearance-none rounded-xl2 border border-line bg-surface-soft py-2 pl-3 pr-9 text-sm text-ink shadow-soft transition-colors hover:border-line-strong focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/25"
          >
            <option :value="null" disabled>Select a folder…</option>
            <option v-for="o in folderOptions" :key="o.id" :value="o.id">{{ o.label }}</option>
          </select>
          <AppIcon
            name="chevron-down"
            class="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted"
          />
        </div>
        <p v-if="folderOptions.length === 0" class="mt-1 text-xs text-ink-muted">
          This space has no folders.
        </p>
      </div>

      <div v-else-if="kind === 'document'">
        <div class="relative">
          <select
            v-model.number="selectedDocumentId"
            class="w-full appearance-none rounded-xl2 border border-line bg-surface-soft py-2 pl-3 pr-9 text-sm text-ink shadow-soft transition-colors hover:border-line-strong focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/25"
          >
            <option :value="null" disabled>Select a document…</option>
            <option v-for="d in readyDocuments" :key="d.id" :value="d.id">
              {{ d.filename }}
            </option>
          </select>
          <AppIcon
            name="chevron-down"
            class="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted"
          />
        </div>
        <p v-if="readyDocuments.length === 0" class="mt-1 text-xs text-ink-muted">
          No fully-processed documents in this space yet.
        </p>
      </div>
    </template>
  </div>
</template>
