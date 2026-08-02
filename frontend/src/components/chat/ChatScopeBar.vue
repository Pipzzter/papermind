<script setup lang="ts">
/**
 * ChatScopeBar — the always-visible "what am I asking about?" control (v5 · #10).
 *
 * Report #10 was really two complaints in one: you could not *choose* a scope,
 * and the scope you were in was *invisible*. Before v5, opening a document to
 * read it silently switched the composer into page-question mode — a mode change
 * nobody asked for, with nothing on screen to say it had happened.
 *
 * So this bar sits directly above the input and is never hidden and never empty:
 *
 *   ┌────────────────────────────────────────────┐
 *   │ ⌖ Whole space  ▾                     Clear │  ← chip opens the picker
 *   │ Chatting with the whole space · Focus a.pdf│  ← the OFFER (see below)
 *   └────────────────────────────────────────────┘
 *
 * The four kinds map onto two endpoints (ORCHESTRATOR C4); `chatApi.streamMessage`
 * owns that mapping, this component only ever produces a `ChatScope`.
 *
 * THE OFFER. Opening a document must not change the scope by itself — that is
 * exactly the hijack we are undoing. Instead, while a document is open and the
 * scope does not already point at it, we surface a one-click "Focus {filename}"
 * affordance. The user stays in control, and the common case (read the doc, ask
 * a broad question) stops silently breaking.
 *
 * Unavailable kinds are shown DISABLED with the reason spelled out rather than
 * hidden — "Page questions are available for PDFs." tells you why; a missing
 * button teaches you nothing.
 */
import { ref, computed, watch, onBeforeUnmount } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import type { ChatScope, ChatScopeKind, DocumentInfo, Folder } from '@/types'
import { documentScope, folderScope, pageScope, subjectScope } from './chatScope'

type AppIconName = InstanceType<typeof AppIcon>['$props']['name']

const props = withDefaults(
  defineProps<{
    /** The active scope. Never null — the default is WHOLE_SPACE_SCOPE. */
    scope: ChatScope
    /** Folders of the active Space (offered under the `folder` kind). */
    folders?: Folder[]
    /** Documents of the active Space (offered under the `document` kind). */
    documents?: DocumentInfo[]
    /** Document currently open in the viewer — the source for `page` + the offer. */
    openDocument?: DocumentInfo | null
    /** 0-based page shown in the viewer (see chatScope.ts on the numbering). */
    openPage?: number
    /** Locked while a generation is in flight. */
    disabled?: boolean
  }>(),
  {
    folders: () => [],
    documents: () => [],
    openDocument: null,
    openPage: 0,
    disabled: false,
  },
)

const emit = defineEmits<{ (e: 'update:scope', scope: ChatScope): void }>()

const open = ref(false)
const rootRef = ref<HTMLElement | null>(null)

/** Only fully-ingested documents are answerable — the rest have no chunks yet. */
const readyDocuments = computed(() =>
  props.documents.filter((d) => d.status === 'completed'),
)

/** Draft selections so re-opening the picker remembers what you last pointed at. */
const draftFolderId = ref<number | null>(props.scope.folder_id)
const draftDocumentId = ref<number | null>(props.scope.document_id)
watch(
  () => props.scope,
  (s) => {
    if (s.folder_id !== null) draftFolderId.value = s.folder_id
    if (s.document_id !== null) draftDocumentId.value = s.document_id
  },
)

// --- Availability, with a reason for every "no" -----------------------------
const pdfOpen = computed(
  () => props.openDocument !== null && props.openDocument.file_type === 'pdf',
)

const unavailableReason = computed<Partial<Record<ChatScopeKind, string>>>(() => {
  const out: Partial<Record<ChatScopeKind, string>> = {}
  if (props.folders.length === 0) out.folder = 'This space has no folders yet.'
  if (readyDocuments.value.length === 0) {
    out.document = 'No fully-processed documents in this space yet.'
  }
  if (!props.openDocument) out.page = 'Open a document to ask about one of its pages.'
  else if (!pdfOpen.value) out.page = 'Page questions are available for PDFs.'
  return out
})

function isAvailable(kind: ChatScopeKind): boolean {
  return unavailableReason.value[kind] === undefined
}

// --- Chip presentation -------------------------------------------------------
const KIND_ICON: Record<ChatScopeKind, AppIconName> = {
  subject: 'scope',
  folder: 'folder-open',
  document: 'file',
  page: 'file',
}
const KIND_LABEL: Record<ChatScopeKind, string> = {
  subject: 'Whole space',
  folder: 'Folder',
  document: 'Document',
  page: 'This page',
}

const chipIcon = computed(() => KIND_ICON[props.scope.kind])
const chipLabel = computed(() => props.scope.label)

/**
 * The offer: a document is open but the scope points somewhere else. Phrased
 * against the CURRENT scope so it reads correctly from a folder too.
 */
const focusOffer = computed(() => {
  const doc = props.openDocument
  if (!doc) return null
  if (props.scope.document_id === doc.id) return null
  const from =
    props.scope.kind === 'subject' ? 'the whole space' : `“${props.scope.label}”`
  return { from, doc }
})

// --- Picking -----------------------------------------------------------------
function apply(next: ChatScope) {
  emit('update:scope', next)
}

function chooseKind(kind: ChatScopeKind) {
  if (props.disabled || !isAvailable(kind)) return
  if (kind === 'subject') {
    apply(subjectScope())
    open.value = false
    return
  }
  if (kind === 'folder') {
    const folder =
      props.folders.find((f) => f.id === draftFolderId.value) ?? props.folders[0]
    if (!folder) return
    draftFolderId.value = folder.id
    apply(folderScope(folder))
    return
  }
  if (kind === 'document') {
    const docs = readyDocuments.value
    const doc =
      docs.find((d) => d.id === draftDocumentId.value) ??
      docs.find((d) => d.id === props.openDocument?.id) ??
      docs[0]
    if (!doc) return
    draftDocumentId.value = doc.id
    apply(documentScope(doc))
    return
  }
  // page: always the document open in the viewer, at the page being read.
  if (props.openDocument) apply(pageScope(props.openDocument, props.openPage))
}

function onPickFolder(event: Event) {
  const id = Number((event.target as HTMLSelectElement).value)
  const folder = props.folders.find((f) => f.id === id)
  if (!folder) return
  draftFolderId.value = folder.id
  apply(folderScope(folder))
}

function onPickDocument(event: Event) {
  const id = Number((event.target as HTMLSelectElement).value)
  const doc = readyDocuments.value.find((d) => d.id === id)
  if (!doc) return
  draftDocumentId.value = doc.id
  apply(documentScope(doc))
}

/** The offer's one click: focus the open document. */
function focusOpenDocument() {
  const doc = props.openDocument
  if (!doc || props.disabled) return
  apply(documentScope(doc))
}

/**
 * "Clear" now resets the SCOPE, not the viewer. Closing a document you are
 * reading and widening what you are asking about are different actions; before
 * v5 they were the same button, which is why neither worked properly.
 */
function clearScope() {
  if (props.disabled) return
  apply(subjectScope())
  open.value = false
}

// --- Popover plumbing --------------------------------------------------------
function togglePicker() {
  if (props.disabled) return
  open.value = !open.value
}

function onDocumentPointerDown(e: MouseEvent) {
  if (!open.value) return
  if (rootRef.value && !rootRef.value.contains(e.target as Node)) open.value = false
}
function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') open.value = false
}

watch(open, (isOpen) => {
  if (isOpen) {
    document.addEventListener('mousedown', onDocumentPointerDown)
    document.addEventListener('keydown', onKeydown)
  } else {
    document.removeEventListener('mousedown', onDocumentPointerDown)
    document.removeEventListener('keydown', onKeydown)
  }
})
onBeforeUnmount(() => {
  document.removeEventListener('mousedown', onDocumentPointerDown)
  document.removeEventListener('keydown', onKeydown)
})

const KINDS: ChatScopeKind[] = ['subject', 'folder', 'document', 'page']
</script>

<template>
  <div ref="rootRef" class="relative mb-2.5" data-testid="chat-scope-bar">
    <div class="flex items-center gap-2">
      <button
        type="button"
        class="flex min-w-0 max-w-full items-center gap-1.5 rounded-xl border border-accent/30 bg-accent/10 px-2.5 py-1.5 text-xs text-ink-soft transition-colors hover:border-accent/50 hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
        :disabled="disabled"
        :aria-expanded="open"
        aria-haspopup="dialog"
        aria-label="Change what this chat asks about"
        data-testid="chat-scope-chip"
        @click="togglePicker"
      >
        <AppIcon :name="chipIcon" class="h-3.5 w-3.5 shrink-0 text-accent-soft" />
        <span class="truncate font-medium text-ink">{{ chipLabel }}</span>
        <AppIcon
          name="chevron-down"
          class="h-3.5 w-3.5 shrink-0 text-ink-faint transition-transform"
          :class="open ? 'rotate-180' : ''"
        />
      </button>

      <button
        v-if="scope.kind !== 'subject'"
        type="button"
        class="shrink-0 text-xs font-medium text-accent-soft transition-colors hover:text-accent-ink"
        data-testid="chat-scope-clear"
        @click="clearScope"
      >
        Clear
      </button>
    </div>

    <!-- The offer. Opening a document no longer scopes the chat by itself; this
         is how you opt in, in one click. -->
    <p
      v-if="focusOffer"
      class="mt-1.5 flex min-w-0 items-center gap-1 text-[0.7rem] text-ink-faint"
      data-testid="chat-scope-focus-offer"
    >
      <span class="truncate">Chatting with {{ focusOffer.from }}</span>
      <span aria-hidden="true">·</span>
      <button
        type="button"
        class="shrink-0 font-semibold text-accent-soft underline underline-offset-2 transition-colors hover:text-accent-ink"
        @click="focusOpenDocument"
      >
        Focus {{ focusOffer.doc.filename }}
      </button>
    </p>

    <!-- Picker. Anchored upward — the bar lives at the bottom of the pane. -->
    <div
      v-if="open"
      class="absolute bottom-full left-0 z-20 mb-2 w-[min(22rem,100%)] rounded-xl2 border border-line bg-surface p-3 shadow-soft"
      role="dialog"
      aria-label="Chat scope"
      data-testid="chat-scope-picker"
    >
      <p class="mb-2 text-[0.7rem] font-semibold uppercase tracking-wide text-ink-faint">
        Ask about
      </p>

      <div class="flex flex-wrap gap-1.5">
        <button
          v-for="kind in KINDS"
          :key="kind"
          type="button"
          class="rounded-xl border px-2.5 py-1.5 text-xs font-medium transition-colors"
          :class="
            scope.kind === kind
              ? 'border-accent/40 bg-accent/10 text-accent-ink'
              : isAvailable(kind)
                ? 'border-line bg-surface-soft text-ink-muted hover:text-ink'
                : 'cursor-not-allowed border-line bg-surface-soft text-ink-faint opacity-60'
          "
          :disabled="!isAvailable(kind)"
          :title="unavailableReason[kind]"
          :data-testid="`chat-scope-kind-${kind}`"
          @click="chooseKind(kind)"
        >
          {{ KIND_LABEL[kind] }}
        </button>
      </div>

      <!-- Why a kind is greyed out, in words. -->
      <p
        v-for="kind in KINDS.filter((k) => unavailableReason[k])"
        :key="`why-${kind}`"
        class="mt-1.5 text-[0.7rem] text-ink-faint"
        :data-testid="`chat-scope-why-${kind}`"
      >
        {{ unavailableReason[kind] }}
      </p>

      <!-- Folder chooser -->
      <div v-if="scope.kind === 'folder'" class="mt-2.5">
        <label class="mb-1 block text-[0.7rem] font-medium text-ink-muted" for="chat-scope-folder">
          Folder
        </label>
        <div class="relative">
          <select
            id="chat-scope-folder"
            class="w-full appearance-none rounded-xl border border-line bg-surface-soft py-1.5 pl-2.5 pr-8 text-xs text-ink transition-colors hover:border-line-strong focus:border-accent focus:outline-none"
            :value="scope.folder_id ?? ''"
            data-testid="chat-scope-folder-select"
            @change="onPickFolder"
          >
            <option v-for="f in folders" :key="f.id" :value="f.id">{{ f.name }}</option>
          </select>
          <AppIcon
            name="chevron-down"
            class="pointer-events-none absolute right-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted"
          />
        </div>
      </div>

      <!-- Document chooser -->
      <div v-else-if="scope.kind === 'document'" class="mt-2.5">
        <label class="mb-1 block text-[0.7rem] font-medium text-ink-muted" for="chat-scope-document">
          Document
        </label>
        <div class="relative">
          <select
            id="chat-scope-document"
            class="w-full appearance-none rounded-xl border border-line bg-surface-soft py-1.5 pl-2.5 pr-8 text-xs text-ink transition-colors hover:border-line-strong focus:border-accent focus:outline-none"
            :value="scope.document_id ?? ''"
            data-testid="chat-scope-document-select"
            @change="onPickDocument"
          >
            <option v-for="d in readyDocuments" :key="d.id" :value="d.id">
              {{ d.filename }}
            </option>
          </select>
          <AppIcon
            name="chevron-down"
            class="pointer-events-none absolute right-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted"
          />
        </div>
      </div>

      <!-- Page: no chooser — it is whatever the viewer is showing. -->
      <p
        v-else-if="scope.kind === 'page'"
        class="mt-2.5 text-[0.7rem] text-ink-muted"
        data-testid="chat-scope-page-note"
      >
        Answering from the page image itself. Turning the page in the viewer moves
        this scope with it.
      </p>
    </div>
  </div>
</template>
