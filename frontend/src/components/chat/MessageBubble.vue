<script setup lang="ts">
import type { MessageInfo, SourceReference } from '@/types'
import AppIcon from '@/components/ui/AppIcon.vue'

const props = defineProps<{
  message: MessageInfo
  /** Pre-rendered HTML for assistant markdown (with citation buttons). */
  renderedHtml?: string
}>()

const emit = defineEmits<{
  (e: 'cite', source: SourceReference): void
}>()

const isUser = props.message.role === 'user'
const isError = props.message.content.startsWith('Error:')

/**
 * Delegated click handler for inline citation buttons injected via v-html.
 * Preserves the original logic from ChatPage.
 */
function onBubbleClick(e: MouseEvent) {
  const btn = (e.target as HTMLElement).closest('.citation-btn') as HTMLElement | null
  if (btn && props.message.sources) {
    const idx = parseInt(btn.dataset.sourceIdx ?? '-1')
    const source =
      idx >= 0 && idx < props.message.sources.length ? props.message.sources[idx] : undefined
    if (source) emit('cite', source)
  }
}
</script>

<template>
  <div
    class="flex animate-fade-up gap-3"
    :class="isUser ? 'flex-row-reverse' : 'flex-row'"
  >
    <!-- Avatar -->
    <span
      class="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-full text-sm shadow-soft ring-1"
      :class="
        isUser
          ? 'bg-surface-strong text-ink-soft ring-line-strong'
          : 'accent-gradient text-white ring-white/10'
      "
      aria-hidden="true"
    >
      <span v-if="isUser" class="text-xs font-semibold">You</span>
      <AppIcon v-else name="sparkles" class="h-4 w-4" />
    </span>

    <!-- Bubble + sources -->
    <div class="flex min-w-0 max-w-[85%] flex-col gap-2" :class="isUser ? 'items-end' : 'items-start'">
      <div
        class="rounded-2xl px-4 py-3 text-[0.925rem] leading-relaxed shadow-soft"
        :class="[
          isUser
            ? 'rounded-br-md accent-gradient text-white'
            : isError
              ? 'rounded-bl-md border border-danger/40 bg-danger/10 text-danger'
              : 'rounded-bl-md border border-line bg-surface-soft text-ink-soft',
        ]"
      >
        <div
          v-if="message.role === 'assistant'"
          class="markdown"
          v-html="renderedHtml"
          @click="onBubbleClick"
        />
        <div v-else class="whitespace-pre-wrap break-words">{{ message.content }}</div>
      </div>

      <!-- Source badges -->
      <div
        v-if="message.sources && message.sources.length > 0"
        class="flex flex-wrap gap-1.5"
      >
        <button
          v-for="(src, idx) in message.sources"
          :key="idx"
          type="button"
          class="group inline-flex max-w-[16rem] items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 py-1 text-xs text-ink-muted transition-colors hover:border-accent/50 hover:bg-surface-hover hover:text-ink-soft focus-visible:border-accent/60"
          :title="`${src.filename}, page ${src.page_number + 1}`"
          @click="emit('cite', src)"
        >
          <AppIcon name="document" class="h-3.5 w-3.5 shrink-0 text-accent-soft" />
          <span class="truncate">{{ src.filename }}</span>
          <span class="shrink-0 font-mono text-ink-faint group-hover:text-accent-soft"
            >p.{{ src.page_number + 1 }}</span
          >
        </button>
      </div>
    </div>
  </div>
</template>
