<script setup lang="ts">
/**
 * A single chat message row (Session 4 message UX; DECISIONS D4).
 *
 * - User messages render the Instagram-style <UserAvatar> (their Google picture
 *   or initial); the assistant keeps its sparkles mark.
 * - Every message shows a timestamp (from `created_at`).
 * - Assistant messages get a copy-to-clipboard button.
 * - A failed/errored assistant turn gets a Retry action that re-sends the last
 *   user message (the parent owns the re-send via the `retry` emit).
 */
import { computed, ref } from 'vue'
import type { MessageInfo, SourceReference } from '@/types'
import { useAuthStore } from '@/stores/auth'
import { useToast } from '@/composables/useToast'
import AppIcon from '@/components/ui/AppIcon.vue'
import UserAvatar from '@/components/ui/UserAvatar.vue'

const props = defineProps<{
  message: MessageInfo
  /** Pre-rendered HTML for assistant markdown (with citation buttons). */
  renderedHtml?: string
}>()

const emit = defineEmits<{
  (e: 'cite', source: SourceReference): void
  /** Retry a failed assistant turn — parent re-sends the last user message. */
  (e: 'retry'): void
}>()

const auth = useAuthStore()
const toast = useToast()

const isUser = computed(() => props.message.role === 'user')
/** A failed assistant turn: empty, or the store's "Error:" sentinel content. */
const isError = computed(
  () => !isUser.value && props.message.content.startsWith('Error:'),
)

/** Short local time (e.g. "14:32"); full date/time in the title tooltip. */
const timestamp = computed(() => {
  const raw = props.message.created_at
  if (!raw) return ''
  const d = new Date(raw.replace(' ', 'T'))
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
})
const timestampFull = computed(() => {
  const raw = props.message.created_at
  if (!raw) return ''
  const d = new Date(raw.replace(' ', 'T'))
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleString()
})

const copied = ref(false)
async function copyMessage() {
  try {
    await navigator.clipboard.writeText(props.message.content)
    copied.value = true
    toast.success('Copied to clipboard')
    setTimeout(() => (copied.value = false), 1500)
  } catch {
    toast.error('Could not copy the message')
  }
}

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
  <div class="group/msg flex animate-fade-up gap-3" :class="isUser ? 'flex-row-reverse' : 'flex-row'">
    <!-- Avatar: user picture/initial (D4) vs assistant sparkles -->
    <UserAvatar v-if="isUser" :user="auth.user" size="sm" class="mt-0.5" />
    <span
      v-else
      class="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-full accent-gradient text-white shadow-soft ring-1 ring-white/10"
      aria-hidden="true"
    >
      <AppIcon name="sparkles" class="h-4 w-4" />
    </span>

    <!-- Bubble + meta + sources -->
    <div
      class="flex min-w-0 max-w-[85%] flex-col gap-1.5"
      :class="isUser ? 'items-end' : 'items-start'"
    >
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

      <!-- Meta row: timestamp + assistant actions (copy / retry) -->
      <div
        class="flex items-center gap-2 px-1 text-[0.7rem] text-ink-faint"
        :class="isUser ? 'flex-row-reverse' : 'flex-row'"
      >
        <span v-if="timestamp" :title="timestampFull">{{ timestamp }}</span>

        <!-- Assistant-only actions -->
        <template v-if="!isUser">
          <button
            type="button"
            class="inline-flex items-center gap-1 rounded px-1 py-0.5 text-ink-faint opacity-0 transition-opacity hover:text-accent-soft focus-visible:opacity-100 group-hover/msg:opacity-100"
            title="Copy message"
            aria-label="Copy message"
            @click="copyMessage"
          >
            <AppIcon :name="copied ? 'check' : 'copy'" class="h-3.5 w-3.5" />
            <span>{{ copied ? 'Copied' : 'Copy' }}</span>
          </button>
          <button
            v-if="isError"
            type="button"
            class="inline-flex items-center gap-1 rounded px-1 py-0.5 font-medium text-accent-soft transition-colors hover:text-accent-ink"
            title="Retry — re-send your last message"
            aria-label="Retry the last message"
            @click="emit('retry')"
          >
            <AppIcon name="refresh" class="h-3.5 w-3.5" />
            <span>Retry</span>
          </button>
        </template>
      </div>

      <!-- Source badges -->
      <div v-if="message.sources && message.sources.length > 0" class="flex flex-wrap gap-1.5">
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
