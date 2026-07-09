<script setup lang="ts">
/**
 * SpaceViewer — the RIGHT pane of the Space split: a preview toolbar ("Ask in
 * chat") over the reused <DocumentViewer> (PDF pages / image / markdown / text),
 * or a designed empty state when nothing is selected (PRODUCT §4.8). Extracted so
 * it can sit inside the SplitPane (wide) or as a full-width stacked pane (narrow)
 * without duplicating markup.
 *
 * The viewer's own header already carries the "Materials" back button (→ close),
 * filename and open/download. This toolbar only adds the cross-navigation to the
 * space's chat. The PDF "ask about this page" event is forwarded as `ask` so the
 * parent can route to chat too (there is no chat panel on this page).
 */
import AppIcon from '@/components/ui/AppIcon.vue'
import DocumentViewer from '@/components/chat/DocumentViewer.vue'
import type { DocumentInfo } from '@/types'
import type { RouteLocationRaw } from 'vue-router'

defineProps<{
  document: DocumentInfo | null
  page: number
  /** Owner-scoped chat route for "Ask in chat". */
  chatTo: RouteLocationRaw
}>()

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
  <div v-else class="flex h-full flex-col bg-surface-soft">
    <div class="flex shrink-0 items-center justify-between gap-2 border-b border-line bg-canvas-soft/70 px-3 py-2">
      <span class="text-xs font-semibold uppercase tracking-wide text-ink-muted">Preview</span>
      <RouterLink :to="chatTo" class="btn-ghost px-3 py-1.5 text-xs">
        <AppIcon name="chat" class="h-3.5 w-3.5" />
        Ask in chat
        <AppIcon name="arrow-right" class="h-3.5 w-3.5" />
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
