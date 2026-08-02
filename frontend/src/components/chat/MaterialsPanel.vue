<script setup lang="ts">
/**
 * MaterialsPanel — the chat page's right-hand Space/materials panel (Session 4;
 * DECISIONS D6).
 *
 * Replaces the old uploads-notice + is_global checkbox with:
 *  - a Space switcher, so users can change context without hunting the tree;
 *  - a prominent "Add material" CTA that opens Session 3's <UploadModal>
 *    (mounted by the parent) targeting the active Space/folder;
 *  - the existing <SubjectTree> below (unchanged), whose events are forwarded up.
 *
 * v4 (07): the panel no longer draws a "Space › Folder" breadcrumb. There is one
 * breadcrumb in the app now — the page publishes it through `useHeaderContext`
 * and the single `AppHeader` renders it (ORCHESTRATOR C2), so repeating it here
 * was a second source of truth that had to be kept in sync for no benefit.
 *
 * The document viewer is layered OVER this panel by the parent (an overlay), so
 * opening a citation no longer nukes the tree — closing the viewer reveals it
 * again, intact.
 */
import { computed } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import SubjectTree, { type SelectionContext } from './SubjectTree.vue'
import { useMaterialsStore } from '@/stores/materials'
import type { Subject, DocumentInfo } from '@/types'

const props = defineProps<{
  /** The active chat context (subject + optional folder), or null. */
  selected: SelectionContext | null
  /** The active Space, or null when nothing is picked. */
  activeSubject: Subject | null
  /** Document open in the viewer (highlighted in its subject). */
  activeDocumentId: number | null
}>()

const emit = defineEmits<{
  (e: 'select-context', ctx: SelectionContext): void
  (e: 'open-document', payload: { subjectId: number; doc: DocumentInfo }): void
  (e: 'new-subject'): void
  (e: 'upload-into', payload: { subjectId: number; folderId: number | null }): void
  (e: 'close-document'): void
}>()

const materials = useMaterialsStore()

/** Whether a Space is active, so the "Add material" CTA has a target. */
const canAdd = computed(() => props.activeSubject !== null)

function onAddMaterial() {
  if (!props.activeSubject) return
  emit('upload-into', {
    subjectId: props.activeSubject.id,
    folderId: props.selected?.folderId ?? null,
  })
}

function onSwitchSpace(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  if (!value) return
  emit('select-context', { subjectId: Number(value), folderId: null })
}
</script>

<template>
  <div class="flex h-full flex-col bg-canvas-soft/40">
    <!-- Header: Space switcher + Add material. The breadcrumb lives in the ONE
         app header now (useHeaderContext, ORCHESTRATOR C2). -->
    <div class="shrink-0 space-y-2.5 border-b border-line bg-canvas-soft/60 px-3 py-3">
      <!-- Space switcher -->
      <div v-if="materials.subjects.length > 0" class="relative">
        <AppIcon
          name="layers"
          class="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-accent-soft"
        />
        <select
          :value="activeSubject?.id ?? ''"
          aria-label="Switch Space"
          title="Switch Space"
          class="w-full cursor-pointer appearance-none truncate rounded-lg border border-line bg-surface-soft py-2 pl-8 pr-7 text-sm font-medium text-ink shadow-soft transition-colors hover:border-line-strong focus:border-accent focus:outline-none"
          @change="onSwitchSpace"
        >
          <option value="" disabled>Pick a Space…</option>
          <option v-for="s in materials.subjects" :key="s.id" :value="s.id">
            {{ s.name }}
          </option>
        </select>
        <AppIcon
          name="chevron-down"
          class="pointer-events-none absolute right-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-faint"
        />
      </div>

      <!-- Add material CTA -->
      <button
        type="button"
        class="btn-primary w-full justify-center px-3 py-2 text-sm"
        :disabled="!canAdd"
        :title="canAdd ? 'Add material to this Space' : 'Select a Space first'"
        @click="onAddMaterial"
      >
        <AppIcon name="upload" class="h-4 w-4" />
        Add material
      </button>
    </div>

    <!-- Materials tree -->
    <SubjectTree
      :selected="selected"
      :active-document-id="activeDocumentId"
      class="min-h-0 flex-1 overflow-hidden"
      @select-context="(ctx) => emit('select-context', ctx)"
      @open-document="(p) => emit('open-document', p)"
      @new-subject="emit('new-subject')"
      @upload-into="(p) => emit('upload-into', p)"
      @close-document="emit('close-document')"
    />
  </div>
</template>
