<script setup lang="ts">
/**
 * SpaceTabs — the LEFT pane of the Space split: a Materials | Activity | About
 * tab strip over the three tab panes (PRODUCT §4.8). Extracted so it can be
 * placed BOTH inside the SplitPane (wide screens) and stacked (narrow screens)
 * without duplicating the tab markup.
 *
 * Materials stays mounted (v-show) so its folder expansion survives tab switches;
 * Activity mounts on demand (it fetches) and About is cheap.
 */
import { computed } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import MaterialsTab from './MaterialsTab.vue'
import ActivityTab from './ActivityTab.vue'
import AboutTab from './AboutTab.vue'
import type { DocumentInfo, Folder, Subject } from '@/types'

type Tab = 'materials' | 'activity' | 'about'

const props = defineProps<{
  modelValue: Tab
  subject: Subject
  documents: DocumentInfo[]
  folders: Folder[]
  loading: boolean
  loaded: boolean
  activeDocumentId: number | null
  canManage: boolean
  canViewActivity: boolean
  retryingIds: Set<number>
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', tab: Tab): void
  (e: 'select', doc: DocumentInfo): void
  (e: 'move', doc: DocumentInfo): void
  (e: 'delete', doc: DocumentInfo): void
  (e: 'reingest', doc: DocumentInfo): void
  (e: 'upload'): void
}>()

const TABS: { id: Tab; label: string; icon: 'document' | 'clock' | 'user' }[] = [
  { id: 'materials', label: 'Materials', icon: 'document' },
  { id: 'activity', label: 'Activity', icon: 'clock' },
  { id: 'about', label: 'About', icon: 'user' },
]

const docCount = computed(() => props.subject.document_count)
</script>

<template>
  <div class="flex h-full min-h-0 flex-col">
    <!-- Tab strip -->
    <div class="flex shrink-0 items-center gap-1 border-b border-line px-2" role="tablist">
      <button
        v-for="t in TABS"
        :key="t.id"
        type="button"
        role="tab"
        :aria-selected="modelValue === t.id"
        class="relative inline-flex items-center gap-1.5 px-3 py-2.5 text-sm font-medium transition-colors after:pointer-events-none after:absolute after:inset-x-2 after:-bottom-px after:h-0.5 after:rounded-full after:bg-accent after:transition-opacity"
        :class="
          modelValue === t.id
            ? 'text-ink after:opacity-100'
            : 'text-ink-muted hover:text-ink after:opacity-0'
        "
        @click="emit('update:modelValue', t.id)"
      >
        <AppIcon :name="t.icon" class="h-4 w-4" />
        {{ t.label }}
        <span
          v-if="t.id === 'materials' && docCount > 0"
          class="rounded-full bg-surface-strong px-1.5 text-xs font-semibold text-ink-soft"
        >
          {{ docCount }}
        </span>
      </button>
    </div>

    <!-- Panels -->
    <div class="min-h-0 flex-1">
      <MaterialsTab
        v-show="modelValue === 'materials'"
        :documents="documents"
        :folders="folders"
        :loading="loading"
        :loaded="loaded"
        :active-document-id="activeDocumentId"
        :can-manage="canManage"
        :retrying-ids="retryingIds"
        @select="emit('select', $event)"
        @move="emit('move', $event)"
        @delete="emit('delete', $event)"
        @reingest="emit('reingest', $event)"
        @upload="emit('upload')"
      />
      <ActivityTab
        v-if="modelValue === 'activity'"
        :subject-id="subject.id"
        :can-view="canViewActivity"
      />
      <AboutTab v-if="modelValue === 'about'" :subject="subject" />
    </div>
  </div>
</template>
