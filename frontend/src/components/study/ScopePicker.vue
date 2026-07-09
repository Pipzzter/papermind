<script setup lang="ts">
/**
 * Scope picker: choose whether a study artifact is generated from the whole
 * subject, a single folder (recursive), or a single document. Emits a
 * `StudyScope` via v-model:scope. Loads the subject's folders + documents
 * directly (independent of the chat materials store) and only offers documents
 * that have finished ingesting (status completed) since only those have chunks.
 */
import { ref, watch, computed } from 'vue'
import { foldersApi, documentsApi } from '@/api/services'
import type { Folder, DocumentInfo, StudyScope } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'

const props = defineProps<{ subjectId: number; scope: StudyScope }>()
const emit = defineEmits<{ 'update:scope': [value: StudyScope] }>()

type ScopeKind = 'subject' | 'folder' | 'document'

const kind = ref<ScopeKind>('subject')
const folders = ref<Folder[]>([])
const documents = ref<DocumentInfo[]>([])
const loading = ref(false)
const error = ref('')

// The document status field isn't in the base DocumentInfo type, so read it
// loosely — the API includes it for tree status chips.
function docStatus(doc: DocumentInfo): string {
  return (doc as unknown as { status?: string }).status ?? 'completed'
}

const readyDocuments = computed(() => documents.value.filter((d) => docStatus(d) === 'completed'))

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [f, d] = await Promise.all([
      foldersApi.listBySubject(props.subjectId),
      documentsApi.listBySubject(props.subjectId),
    ])
    folders.value = f.folders
    documents.value = d.documents
  } catch {
    error.value = 'Could not load folders/documents for this space.'
  } finally {
    loading.value = false
  }
}

watch(
  () => props.subjectId,
  () => {
    kind.value = 'subject'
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

const selectedFolderId = ref<number | null>(null)
const selectedDocumentId = ref<number | null>(null)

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
