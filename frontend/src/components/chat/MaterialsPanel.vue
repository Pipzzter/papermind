<script setup lang="ts">
/**
 * MaterialsPanel — the chat page's right-hand Space/materials panel (Session 4;
 * DECISIONS D6).
 *
 * Replaces the old uploads-notice + is_global checkbox with:
 *  - an active-Space breadcrumb (Space › Folder) plus a Space switcher, so users
 *    can change context without hunting the tree;
 *  - a prominent "Add material" CTA that opens Session 3's <UploadModal>
 *    (mounted by the parent) targeting the active Space/folder;
 *  - the existing <SubjectTree> below (unchanged), whose events are forwarded up.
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
  /** Name of the active folder (when the context is a folder), else null. */
  activeFolderName: string | null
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

/**
 * v3 (S5): the breadcrumb Space name links to the canonical Space page
 * `/space/{owner}/{slug}` (Session 4's route — a string link that 404s
 * gracefully until it merges). Null when the owner has no handle -> plain text.
 */
const spaceLink = computed(() =>
  props.activeSubject?.owner_username
    ? `/space/${props.activeSubject.owner_username}/${props.activeSubject.slug}`
    : null,
)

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
    <!-- Header: breadcrumb + switcher + Add material -->
    <div class="shrink-0 space-y-2.5 border-b border-line bg-canvas-soft/60 px-3 py-3">
      <div class="flex items-center justify-between gap-2">
        <!-- Breadcrumb -->
        <div class="flex min-w-0 items-center gap-1.5 text-sm">
          <AppIcon name="layers" class="h-4 w-4 shrink-0 text-accent-soft" />
          <template v-if="activeSubject">
            <!-- Space name -> canonical Space page (Session 4's route). -->
            <RouterLink
              v-if="spaceLink"
              :to="spaceLink"
              class="min-w-0 truncate rounded font-semibold text-ink transition-colors hover:text-accent-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
              :title="`Open the ${activeSubject.name} space`"
            >
              {{ activeSubject.name }}
            </RouterLink>
            <span v-else class="min-w-0 truncate font-semibold text-ink">{{ activeSubject.name }}</span>
            <template v-if="activeFolderName">
              <AppIcon name="chevron-right" class="h-3.5 w-3.5 shrink-0 text-ink-faint" />
              <span class="min-w-0 truncate text-ink-soft">{{ activeFolderName }}</span>
            </template>
          </template>
          <span v-else class="text-ink-muted">No Space selected</span>
        </div>

        <!-- Space switcher (compact) -->
        <div v-if="materials.subjects.length > 0" class="relative shrink-0">
          <select
            :value="activeSubject?.id ?? ''"
            aria-label="Switch Space"
            title="Switch Space"
            class="max-w-[9rem] cursor-pointer appearance-none truncate rounded-lg border border-line bg-surface-soft py-1.5 pl-2.5 pr-7 text-xs text-ink-soft shadow-soft transition-colors hover:border-line-strong focus:border-accent focus:outline-none"
            @change="onSwitchSpace"
          >
            <option value="" disabled>Switch Space…</option>
            <option v-for="s in materials.subjects" :key="s.id" :value="s.id">
              {{ s.name }}
            </option>
          </select>
          <AppIcon
            name="chevron-down"
            class="pointer-events-none absolute right-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-faint"
          />
        </div>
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
