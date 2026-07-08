<script setup lang="ts">
/**
 * Keyboard-accessible "Move to…" folder picker for a document — the non-drag
 * alternative to drag-and-drop moves (accessibility, Task 6). Lists the subject
 * root plus every folder (indented by depth) as radio-style choices; confirming
 * moves the document via the parent.
 */
import { computed, ref } from 'vue'
import AppModal from '@/components/ui/AppModal.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import { buildTree, type TreeFolderNode } from './materialTree'
import type { DocumentInfo, Folder } from '@/types'

const props = defineProps<{
  document: DocumentInfo
  folders: Folder[]
  /** True while the move request is in flight. */
  moving?: boolean
  error?: string
}>()

const emit = defineEmits<{
  (e: 'confirm', folderId: number | null): void
  (e: 'cancel'): void
}>()

/** Flatten the folder tree to a depth-annotated list for indented display. */
interface Choice {
  id: number | null
  name: string
  depth: number
}

const choices = computed<Choice[]>(() => {
  const { rootFolders } = buildTree(props.folders, [])
  const out: Choice[] = [{ id: null, name: 'Subject root', depth: 0 }]
  const walk = (nodes: TreeFolderNode[], depth: number) => {
    for (const n of nodes) {
      out.push({ id: n.id, name: n.name, depth })
      if (n.folders.length) walk(n.folders, depth + 1)
    }
  }
  walk(rootFolders, 1)
  return out
})

// Preselect the document's current location.
const selected = ref<number | null>(props.document.folder_id ?? null)

const isCurrent = (id: number | null) => (props.document.folder_id ?? null) === id

function onConfirm() {
  if (props.moving) return
  if (selected.value === (props.document.folder_id ?? null)) {
    emit('cancel') // no-op move
    return
  }
  emit('confirm', selected.value)
}
</script>

<template>
  <AppModal
    :title="`Move “${document.filename}”`"
    description="Choose where this document should live."
    max-width-class="max-w-md"
    :persistent="moving"
    :hide-close="moving"
    @close="emit('cancel')"
  >
    <ul class="scroll-thin max-h-72 space-y-1 overflow-y-auto pr-1" role="radiogroup">
      <li v-for="choice in choices" :key="choice.id ?? 'root'">
        <button
          type="button"
          role="radio"
          :aria-checked="selected === choice.id"
          class="flex w-full items-center gap-2 rounded-lg border px-3 py-2 text-left text-sm transition-colors"
          :class="
            selected === choice.id
              ? 'border-accent/50 bg-accent/10 text-ink'
              : 'border-line bg-surface-soft text-ink-soft hover:border-line-strong hover:text-ink'
          "
          :style="{ paddingLeft: `${choice.depth * 1 + 0.75}rem` }"
          :disabled="moving"
          @click="selected = choice.id"
        >
          <AppIcon
            :name="choice.id === null ? 'book' : 'folder'"
            class="h-4 w-4 shrink-0 text-accent-soft"
          />
          <span class="min-w-0 flex-1 truncate">{{ choice.name }}</span>
          <span v-if="isCurrent(choice.id)" class="shrink-0 text-xs text-ink-faint">current</span>
          <AppIcon
            v-if="selected === choice.id"
            name="check"
            class="h-4 w-4 shrink-0 text-accent-soft"
          />
        </button>
      </li>
    </ul>

    <div
      v-if="error"
      class="mt-3 flex items-start gap-2 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-xs text-danger"
    >
      <AppIcon name="alert" class="mt-0.5 h-3.5 w-3.5 shrink-0" />
      <span class="min-w-0 flex-1">{{ error }}</span>
    </div>

    <template #footer>
      <button type="button" class="btn-ghost px-4 py-2.5 text-sm" :disabled="moving" @click="emit('cancel')">
        Cancel
      </button>
      <button
        type="button"
        class="btn-primary px-4 py-2.5 text-sm"
        :disabled="moving || selected === (document.folder_id ?? null)"
        @click="onConfirm"
      >
        <AppIcon v-if="moving" name="spinner" class="h-4 w-4 animate-spin" />
        <span>{{ moving ? 'Moving…' : 'Move here' }}</span>
      </button>
    </template>
  </AppModal>
</template>
