<script setup lang="ts">
/**
 * SpaceViewer — the material preview that takes over the workbench's right pane
 * when a document is selected (06-space-workbench §1). A slim toolbar (back
 * affordance + filename + "Ask in chat") over the reused <DocumentViewer>
 * (PDF pages / image / markdown / text).
 *
 * The viewer replaces the tab content but NOT the `?tab=` query, so closing it
 * returns you to whichever tab you were on — hence the explicit "Back to
 * {backLabel}" button; DocumentViewer's own header back button emits the same
 * `close`.
 *
 * The PDF "ask about this page" event is forwarded as `ask` so the parent can
 * route to chat (there is no chat panel on this page).
 */
import AppIcon from '@/components/ui/AppIcon.vue'
import DocumentViewer from '@/components/chat/DocumentViewer.vue'
import type { DocumentInfo } from '@/types'
import type { RouteLocationRaw } from 'vue-router'

withDefaults(
  defineProps<{
    document: DocumentInfo | null
    page: number
    /** Owner-scoped chat route for "Ask in chat". */
    chatTo: RouteLocationRaw
    /** Where the back button says it returns to (the active tab's label). */
    backLabel?: string
  }>(),
  { backLabel: 'Overview' },
)

const emit = defineEmits<{
  (e: 'update:page', page: number): void
  (e: 'close'): void
  (e: 'ask'): void
}>()
</script>

<template>
  <!-- Empty state -->
  <div
    v-if="!document"
    class="flex h-full flex-col items-center justify-center bg-surface-soft/40 px-6 py-10 text-center"
  >
    <span class="grid h-14 w-14 place-items-center rounded-xl2 bg-accent/12 text-accent-ink">
      <AppIcon name="document" class="h-7 w-7" />
    </span>
    <p class="mt-4 font-display text-lg font-medium text-ink">Select a material to preview</p>
    <p class="mt-1 max-w-xs text-sm text-ink-muted">
      Pick a document from the list to read it here without leaving the space.
    </p>
  </div>

  <!-- Preview -->
  <div v-else class="flex h-full min-h-0 flex-col bg-surface-soft">
    <div
      class="flex shrink-0 items-center justify-between gap-2 border-b border-line bg-canvas-soft/70 px-2 py-1.5"
    >
      <button type="button" class="btn-ghost shrink-0 px-2.5 py-1.5 text-xs" @click="emit('close')">
        <AppIcon name="arrow-left" class="h-3.5 w-3.5" />
        Back to {{ backLabel }}
      </button>
      <span class="min-w-0 flex-1 truncate text-center text-xs text-ink-muted">
        {{ document.filename }}
      </span>
      <RouterLink :to="chatTo" class="btn-ghost shrink-0 px-2.5 py-1.5 text-xs">
        <AppIcon name="chat" class="h-3.5 w-3.5" />
        <span class="hidden sm:inline">Ask in chat</span>
      </RouterLink>
    </div>
    <div class="min-h-0 flex-1">
      <DocumentViewer
        :document="document"
        :page="page"
        @update:page="(p: number) => emit('update:page', p)"
        @close="emit('close')"
        @ask-page="emit('ask')"
      />
    </div>
  </div>
</template>
