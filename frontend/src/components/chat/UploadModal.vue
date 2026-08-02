<script setup lang="ts">
/**
 * UploadModal — multi-format upload dialog (Session 3; DECISIONS D2 + D7).
 *
 * Self-contained so it can be launched from anywhere (Session 4 mounts it behind
 * an "Add material" CTA). Built on `<AppModal>`. Features:
 *  - drag-drop + file picker accepting PDF / Markdown / TXT / images;
 *  - a per-file list with live status (queued → uploading → done/failed);
 *  - an explicit visibility choice — "Members only" (default) / "Visible to
 *    visitors" — shown ONLY when the target space is public (ORCHESTRATOR C2);
 *  - a disambiguated 403 (no AI key at all vs. no permission);
 *  - a per-upload provider choice (v4) sent as a multipart form field, so the
 *    whole batch is ingested by the model the user picked. It renders nothing
 *    unless the account actually has two providers to choose between.
 *
 * Uploads run through the materials store (which inserts each new `pending`
 * document into the tree cache and starts status polling), so the tree updates
 * itself; `uploaded` is emitted as a signal for any extra parent handling.
 *
 * On the visibility copy (fixes-v5 #9): this control used to offer "Only me" vs
 * "Shared with everyone", and users correctly reported that the choice "makes no
 * difference". It was the LABEL that was wrong, not the flag. `is_global` only
 * decides whether a **non-member browsing a public space** sees the document;
 * every member of the space sees every document either way. So "Only me" was
 * simply false. The wording below is frozen in ORCHESTRATOR C2 and is shared
 * verbatim with the per-document toggle in `DocumentRow`.
 */
import { ref, computed } from 'vue'
import { ApiError } from '@/api/client'
import { useMaterialsStore } from '@/stores/materials'
import { useToast } from '@/composables/useToast'
import type { AiProvider, FileType } from '@/types'
import AppModal from '@/components/ui/AppModal.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import ProviderPicker from '@/components/ui/ProviderPicker.vue'

const props = withDefaults(
  defineProps<{
    /** Target space id. */
    subjectId: number
    /** Whether the target space is public — gates the visibility choice. */
    subjectIsGlobal: boolean
    /** Target folder (null = subject root). */
    folderId?: number | null
    /** Space name for the dialog copy (optional). */
    subjectName?: string
  }>(),
  { folderId: null, subjectName: '' },
)

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'uploaded', payload: { count: number }): void
}>()

const materials = useMaterialsStore()
const toast = useToast()

/** Accepted extensions (mirrors the backend allow-list). */
const ACCEPT_ATTR = '.pdf,.md,.markdown,.txt,.png,.jpg,.jpeg,.webp'
const ALLOWED_EXT = ['pdf', 'md', 'markdown', 'txt', 'png', 'jpg', 'jpeg', 'webp']

type UploadState = 'ready' | 'uploading' | 'done' | 'error'
interface PendingUpload {
  key: string
  file: File
  state: UploadState
  error: string
}

const items = ref<PendingUpload[]>([])
/**
 * 'members' (default) = `is_global: false`; 'visitors' = `is_global: true`.
 * Named after what the flag actually controls — see the header note.
 */
const visibility = ref<'members' | 'visitors'>('members')
/** Per-upload provider override; null = use the account default. */
const provider = ref<AiProvider | null>(null)
const dragOver = ref(false)
const uploading = ref(false)
const skippedNote = ref('')
/** 403 disambiguation: no AI key at all vs. lack of permission. */
const needsKey = ref(false)
const permissionError = ref('')

const fileInput = ref<HTMLInputElement | null>(null)
let seq = 0

const readyCount = computed(() => items.value.filter((i) => i.state === 'ready').length)
const doneCount = computed(() => items.value.filter((i) => i.state === 'done').length)
const hasItems = computed(() => items.value.length > 0)

function extOf(name: string): string {
  const dot = name.lastIndexOf('.')
  return dot === -1 ? '' : name.slice(dot + 1).toLowerCase()
}

/** Map an extension to a coarse file family for the row's icon + label. */
function familyOf(name: string): FileType {
  const ext = extOf(name)
  if (ext === 'pdf') return 'pdf'
  if (ext === 'md' || ext === 'markdown') return 'markdown'
  if (ext === 'txt') return 'text'
  return 'image'
}

// Narrow literal type so <AppIcon :name> (which expects its IconName union) is
// satisfied without importing the private IconName type.
const FAMILY_ICON: Record<FileType, 'document' | 'file'> = {
  pdf: 'document',
  markdown: 'file',
  text: 'file',
  image: 'file',
}

function addFiles(fileList: FileList | File[] | null) {
  if (!fileList) return
  skippedNote.value = ''
  const incoming = Array.from(fileList)
  let skipped = 0
  for (const file of incoming) {
    if (!ALLOWED_EXT.includes(extOf(file.name))) {
      skipped += 1
      continue
    }
    items.value.push({ key: `f${seq++}`, file, state: 'ready', error: '' })
  }
  if (skipped > 0) {
    skippedNote.value = `Skipped ${skipped} unsupported file${skipped === 1 ? '' : 's'}. Allowed: PDF, Markdown, TXT, PNG, JPG, WebP.`
  }
}

function onPick() {
  fileInput.value?.click()
}
function onFileInput(e: Event) {
  const input = e.target as HTMLInputElement
  addFiles(input.files)
  input.value = '' // allow re-selecting the same file
}
function onDrop(e: DragEvent) {
  dragOver.value = false
  addFiles(e.dataTransfer?.files ?? null)
}
function removeItem(key: string) {
  if (uploading.value) return
  items.value = items.value.filter((i) => i.key !== key)
}

async function startUpload() {
  if (uploading.value || readyCount.value === 0) return
  uploading.value = true
  needsKey.value = false
  permissionError.value = ''

  // is_global is only meaningful (and only honored server-side) in a public space.
  const isGlobal = props.subjectIsGlobal && visibility.value === 'visitors'

  for (const item of items.value) {
    if (item.state !== 'ready') continue
    item.state = 'uploading'
    item.error = ''
    try {
      await materials.uploadDocument(
        props.subjectId,
        item.file,
        isGlobal,
        props.folderId ?? null,
        provider.value,
      )
      item.state = 'done'
    } catch (err) {
      item.state = 'error'
      if (err instanceof ApiError && err.status === 403) {
        const detail = err.message || ''
        // Disambiguate: no usable AI key vs. no permission. The backend's copy
        // is "Add a Gemini or OpenAI API key in your profile to chat and
        // upload." — "api key" is the stable part, the vendor names are not.
        if (/gemini|openai|api key/i.test(detail)) {
          needsKey.value = true
          item.error = 'AI API key required'
        } else {
          permissionError.value = detail || 'You do not have permission to upload here.'
          item.error = permissionError.value
        }
        // The rest of the batch would fail identically — stop here.
        break
      }
      item.error = err instanceof Error ? err.message : 'Upload failed'
    }
  }

  uploading.value = false

  const successes = doneCount.value
  if (successes > 0) {
    emit('uploaded', { count: successes })
    toast.success(
      successes === 1 ? 'Material added' : `${successes} materials added`,
    )
  }
  // Close automatically only on a clean full success.
  const clean =
    !needsKey.value &&
    !permissionError.value &&
    items.value.every((i) => i.state === 'done')
  if (clean && successes > 0) emit('close')
}
</script>

<template>
  <AppModal
    :title="subjectName ? `Add materials to ${subjectName}` : 'Add materials'"
    max-width-class="max-w-xl"
    :persistent="uploading"
    @close="emit('close')"
  >
    <div class="space-y-4">
      <!-- Drop zone / picker -->
      <div
        data-testid="dropzone"
        class="rounded-xl border-2 border-dashed px-6 py-8 text-center transition-colors"
        :class="dragOver ? 'border-accent bg-accent/10' : 'border-line bg-surface-soft/50'"
        @dragover.prevent="dragOver = true"
        @dragenter.prevent="dragOver = true"
        @dragleave.prevent="dragOver = false"
        @drop.prevent="onDrop"
      >
        <AppIcon name="upload" class="mx-auto h-7 w-7 text-accent-soft" />
        <p class="mt-2 text-sm text-ink">
          Drag &amp; drop files here, or
          <button
            type="button"
            class="font-medium text-accent-soft underline underline-offset-2 hover:text-accent-ink"
            @click="onPick"
          >
            browse
          </button>
        </p>
        <p class="mt-1 text-xs text-ink-muted">PDF, Markdown, text, or images (PNG, JPG, WebP)</p>
        <input
          ref="fileInput"
          type="file"
          :accept="ACCEPT_ATTR"
          multiple
          class="hidden"
          @change="onFileInput"
        />
      </div>

      <p v-if="skippedNote" class="text-xs text-warn">{{ skippedNote }}</p>

      <!-- Selected files with per-file status -->
      <ul v-if="hasItems" class="max-h-52 space-y-1.5 overflow-auto scroll-thin">
        <li
          v-for="item in items"
          :key="item.key"
          class="flex items-center gap-2 rounded-lg border border-line bg-surface px-2.5 py-1.5 text-sm"
        >
          <AppIcon :name="FAMILY_ICON[familyOf(item.file.name)]" class="h-4 w-4 shrink-0 text-ink-muted" />
          <span class="min-w-0 flex-1 truncate text-ink" :title="item.file.name">{{ item.file.name }}</span>

          <!-- Per-file status -->
          <span v-if="item.state === 'ready'" class="shrink-0 text-xs text-ink-muted">Ready</span>
          <span v-else-if="item.state === 'uploading'" class="inline-flex shrink-0 items-center gap-1 text-xs text-accent-ink">
            <AppIcon name="spinner" class="h-3.5 w-3.5 animate-spin" />
            Uploading…
          </span>
          <span v-else-if="item.state === 'done'" class="inline-flex shrink-0 items-center gap-1 text-xs text-success">
            <AppIcon name="check" class="h-3.5 w-3.5" />
            Done
          </span>
          <span
            v-else
            class="inline-flex shrink-0 items-center gap-1 text-xs text-danger"
            :title="item.error"
          >
            <AppIcon name="alert" class="h-3.5 w-3.5" />
            Failed
          </span>

          <button
            v-if="item.state === 'ready' && !uploading"
            type="button"
            class="grid h-6 w-6 shrink-0 place-items-center rounded text-ink-muted hover:bg-surface-soft hover:text-ink"
            :aria-label="`Remove ${item.file.name}`"
            @click="removeItem(item.key)"
          >
            <AppIcon name="close" class="h-3.5 w-3.5" />
          </button>
        </li>
      </ul>

      <!-- Visibility control: ONLY when the space is public. Wording frozen in
           ORCHESTRATOR C2 — never "Private" or "Only me" for a document. -->
      <fieldset
        v-if="subjectIsGlobal"
        data-testid="visibility-control"
        class="rounded-xl border border-line bg-surface-soft/40 p-3"
      >
        <legend class="px-1 text-xs font-semibold uppercase tracking-wide text-ink-muted">
          Who can see these?
        </legend>
        <label class="flex cursor-pointer items-start gap-2.5 rounded-lg p-2 hover:bg-surface-soft">
          <input v-model="visibility" type="radio" value="members" class="mt-0.5" :disabled="uploading" />
          <span class="min-w-0">
            <span class="flex items-center gap-1.5 text-sm font-medium text-ink">
              <AppIcon name="users" class="h-3.5 w-3.5 text-ink-soft" />
              Members only
            </span>
            <span class="text-xs text-ink-muted">Everyone who joins this space can see it.</span>
          </span>
        </label>
        <label class="flex cursor-pointer items-start gap-2.5 rounded-lg p-2 hover:bg-surface-soft">
          <input v-model="visibility" type="radio" value="visitors" class="mt-0.5" :disabled="uploading" />
          <span class="min-w-0">
            <span class="flex items-center gap-1.5 text-sm font-medium text-ink">
              <AppIcon name="globe" class="h-3.5 w-3.5 text-accent-soft" />
              Visible to visitors
            </span>
            <span class="text-xs text-ink-muted">
              Anyone browsing this public space can see it, without joining.
            </span>
          </span>
        </label>
      </fieldset>

      <!-- Private space: no choice to make. The SPACE is private (that part is
           true), so every material in it is members-only by construction. -->
      <p
        v-else
        data-testid="private-note"
        class="flex items-start gap-1.5 rounded-lg border border-line bg-surface-soft/40 px-3 py-2 text-xs text-ink-muted"
      >
        <AppIcon name="lock" class="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-soft" />
        <span>This space is private, so materials are visible to its members only.</span>
      </p>

      <!-- Which model reads these files. Renders nothing with <2 providers. -->
      <ProviderPicker
        v-model="provider"
        label="Process these with"
        :disabled="uploading"
      />

      <!-- No AI key (403): prominent, actionable -->
      <div
        v-if="needsKey"
        class="rounded-lg border border-accent/50 bg-accent/10 px-3 py-2.5 text-xs text-accent-ink"
      >
        <div class="flex items-start gap-2">
          <AppIcon name="key" class="mt-0.5 h-4 w-4 shrink-0" />
          <div class="min-w-0 flex-1">
            <p class="font-semibold text-ink">AI API key required</p>
            <p class="mt-0.5 text-accent-ink/90">
              Uploading and processing materials needs an AI API key in your settings.
            </p>
          </div>
        </div>
        <RouterLink
          :to="{ name: 'settings' }"
          class="btn-primary mt-2.5 w-full justify-center px-3 py-2 text-xs"
        >
          <AppIcon name="key" class="h-3.5 w-3.5" />
          Add an AI key
        </RouterLink>
      </div>

      <!-- Permission error (403, not a key issue) -->
      <p
        v-else-if="permissionError"
        class="flex items-start gap-2 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-xs text-danger"
      >
        <AppIcon name="alert" class="mt-0.5 h-3.5 w-3.5 shrink-0" />
        <span class="min-w-0 flex-1">{{ permissionError }}</span>
      </p>
    </div>

    <template #footer>
      <button type="button" class="btn-ghost px-4 py-2 text-sm" :disabled="uploading" @click="emit('close')">
        {{ doneCount > 0 ? 'Done' : 'Cancel' }}
      </button>
      <button
        type="button"
        data-testid="upload-submit"
        class="btn-primary px-4 py-2 text-sm disabled:cursor-not-allowed disabled:opacity-50"
        :disabled="uploading || readyCount === 0"
        @click="startUpload"
      >
        <AppIcon v-if="uploading" name="spinner" class="h-4 w-4 animate-spin" />
        <AppIcon v-else name="upload" class="h-4 w-4" />
        {{ uploading ? 'Uploading…' : `Upload ${readyCount || ''} file${readyCount === 1 ? '' : 's'}`.trim() }}
      </button>
    </template>
  </AppModal>
</template>
