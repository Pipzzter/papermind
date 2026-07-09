<script setup lang="ts">
/**
 * Chat conversation pane: message list + streaming assistant bubble + composer.
 *
 * Reads live state from the Pinia chat store (messages, streaming flags,
 * needs-key). Rendering:
 *  - assistant markdown is rendered XSS-safely via `renderMarkdown` (citations
 *    become escaped <button>s; see markdown.ts). Re-rendering per delta is fine
 *    at this scale.
 *  - the ThinkingIndicator shows ONLY until the first delta arrives
 *    (`streaming && !streamStarted`) — no more "dead air" after streaming began.
 *  - while streaming, the send button becomes a Stop button wired to the store's
 *    AbortController.
 *
 * Two send modes, chosen by whether a document page is open (`pageContext`):
 *  - subject/folder chat  → emits `send`,
 *  - "ask about this page" → emits `ask-page` (page-question styling).
 * A 403 (missing Gemini key) raises `chat.needsKey`, surfaced as an inline
 * banner linking to /profile (mirrors the upload flow's pattern).
 */
import { ref, computed, watch, nextTick } from 'vue'
import { useChatStore } from '@/stores/chat'
import { renderMarkdown } from './markdown'
import MessageBubble from './MessageBubble.vue'
import ThinkingIndicator from './ThinkingIndicator.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import type { SourceReference } from '@/types'

const props = defineProps<{
  /** Whether a chat context (subject/folder) is selected. */
  hasContext: boolean
  /** Heading label for the empty state (subject or folder name). */
  contextLabel: string | null
  /**
   * The document page currently open in the viewer, or null. When present the
   * composer targets "ask about this page"; otherwise subject/folder chat.
   */
  pageContext: { filename: string; page: number } | null
  /**
   * True when the active Space has finished loading but has ZERO completed
   * (indexed) documents. Surfaces a helpful "add some" hint instead of letting
   * the model silently answer "No relevant sources found." (Session 4 edge state.)
   */
  noIndexedMaterials?: boolean
}>()

const emit = defineEmits<{
  (e: 'send', message: string): void
  (e: 'ask-page', message: string): void
  /** A citation button was clicked — jump the viewer to that source's page. */
  (e: 'cite', source: SourceReference): void
  /** User cleared the page context chip. */
  (e: 'clear-page'): void
  /** Retry a failed assistant turn — re-send the last user message. */
  (e: 'retry'): void
  /** "Add material" pressed from the empty-materials hint. */
  (e: 'add-material'): void
}>()

const chat = useChatStore()

const inputMessage = ref('')
const messagesContainer = ref<HTMLElement | null>(null)

/** Composer usable when a context is selected OR a document page is open. */
const canChat = computed(() => props.hasContext || props.pageContext !== null)
/** Show the "thinking" dots only before the first streamed delta. */
const showThinking = computed(() => chat.streaming && !chat.streamStarted)

const placeholder = computed(() => {
  if (props.pageContext) return `Ask about page ${props.pageContext.page + 1}…`
  if (props.hasContext) return 'Ask a question about the selected materials…'
  return 'Select a Space to start chatting.'
})

/** Render an assistant message's markdown + citations (memoised per call). */
function rendered(content: string, sources?: SourceReference[] | null): string {
  return renderMarkdown(content, sources)
}

function onSubmit() {
  const text = inputMessage.value.trim()
  if (!text || !canChat.value || chat.streaming) return
  inputMessage.value = ''
  if (props.pageContext) emit('ask-page', text)
  else emit('send', text)
}

function onStop() {
  chat.abort()
}

async function scrollToBottom() {
  await nextTick()
  const el = messagesContainer.value
  if (el) el.scrollTop = el.scrollHeight
}

// Auto-scroll as messages grow / stream. Watching length + the last message's
// content keeps us pinned to the bottom during streaming without deep-watching
// every message object.
watch(
  () => [
    chat.messages.length,
    chat.messages[chat.messages.length - 1]?.content,
    showThinking.value,
  ],
  () => scrollToBottom(),
)

defineExpose({ scrollToBottom })
</script>

<template>
  <div class="flex h-full flex-col">
    <!-- Messages -->
    <div
      ref="messagesContainer"
      class="scroll-thin flex-1 space-y-5 overflow-y-auto px-4 py-6 sm:px-6"
    >
      <!-- No context + no document open -->
      <div
        v-if="!hasContext && !pageContext"
        class="flex h-full flex-col items-center justify-center text-center"
      >
        <span
          class="grid h-16 w-16 place-items-center rounded-2xl border border-line bg-surface text-accent shadow-soft"
        >
          <AppIcon name="layers" class="h-8 w-8" />
        </span>
        <h2 class="mt-5 text-lg font-semibold text-ink">Select a Space to start</h2>
        <p class="mt-2 max-w-xs text-sm text-ink-muted">
          Pick a Space (or a folder) from the materials panel to start chatting.
        </p>
      </div>

      <!-- Space selected but nothing indexed yet: guide the user to add materials
           instead of letting the model answer "No relevant sources found." -->
      <div
        v-else-if="noIndexedMaterials && !pageContext && chat.messages.length === 0"
        class="flex h-full flex-col items-center justify-center text-center"
      >
        <span
          class="grid h-16 w-16 place-items-center rounded-2xl border border-line bg-surface text-accent shadow-soft"
        >
          <AppIcon name="upload" class="h-8 w-8" />
        </span>
        <h2 class="mt-5 text-lg font-semibold text-ink">No indexed materials yet</h2>
        <p class="mt-2 max-w-sm text-sm text-ink-muted">
          Add some materials to this Space so PaperMind has something to search.
          Newly uploaded files appear here once they finish processing.
        </p>
        <button type="button" class="btn-primary mt-4 px-4 py-2 text-sm" @click="emit('add-material')">
          <AppIcon name="upload" class="h-4 w-4" />
          Add material
        </button>
      </div>

      <!-- Context/document selected, no messages -->
      <div
        v-else-if="chat.messages.length === 0"
        class="flex h-full flex-col items-center justify-center text-center"
      >
        <span
          class="grid h-16 w-16 place-items-center rounded-2xl accent-gradient text-white shadow-glow ring-1 ring-white/10"
        >
          <AppIcon name="sparkles" class="h-8 w-8" />
        </span>
        <h2 class="mt-5 text-lg font-semibold text-ink">
          <template v-if="pageContext">Ask about this page</template>
          <template v-else-if="contextLabel">Ask about {{ contextLabel }}</template>
          <template v-else>Ask about this document</template>
        </h2>
        <p class="mt-2 max-w-sm text-sm text-ink-muted">
          PaperMind searches the selected materials and answers with citations you can open.
        </p>
      </div>

      <!-- Conversation -->
      <template v-else>
        <MessageBubble
          v-for="msg in chat.messages"
          :key="msg.id"
          :message="msg"
          :rendered-html="msg.role === 'assistant' ? rendered(msg.content, msg.sources) : undefined"
          @cite="(s) => emit('cite', s)"
          @retry="emit('retry')"
        />
      </template>

      <ThinkingIndicator v-if="showThinking" class="animate-fade-up" />
    </div>

    <!-- Composer -->
    <div class="shrink-0 border-t border-line bg-canvas-soft/60 px-4 py-3.5 sm:px-6">
      <!-- Missing Gemini key (403): actionable inline banner (matches upload flow). -->
      <div
        v-if="chat.needsKey"
        class="mb-2.5 rounded-lg border border-accent/50 bg-accent/10 px-3 py-2.5 text-xs text-accent-ink"
      >
        <div class="flex items-start gap-2">
          <AppIcon name="key" class="mt-0.5 h-4 w-4 shrink-0" />
          <div class="min-w-0 flex-1">
            <p class="font-semibold text-ink">Gemini API key required</p>
            <p class="mt-0.5 text-accent-ink/90">
              Chatting with your materials needs a Gemini API key on your profile.
            </p>
          </div>
        </div>
        <RouterLink to="/profile" class="btn-primary mt-2.5 w-full justify-center px-3 py-2 text-xs">
          <AppIcon name="key" class="h-3.5 w-3.5" />
          Add your Gemini key
        </RouterLink>
      </div>

      <!-- Page-context chip (distinct "page question" styling) -->
      <div
        v-if="pageContext"
        class="mb-2.5 flex items-center gap-2 rounded-xl border border-accent/30 bg-accent/10 px-3 py-1.5 text-xs"
      >
        <AppIcon name="pin" class="h-3.5 w-3.5 shrink-0 text-accent-soft" />
        <span class="min-w-0 flex-1 truncate text-ink-soft">
          Asking about <span class="font-medium text-ink">{{ pageContext.filename }}</span>
          · page {{ pageContext.page + 1 }}
        </span>
        <button
          type="button"
          class="shrink-0 font-medium text-accent-soft transition-colors hover:text-accent-ink"
          @click="emit('clear-page')"
        >
          Clear
        </button>
      </div>

      <form class="flex items-end gap-2.5" @submit.prevent="onSubmit">
        <div class="relative flex-1">
          <input
            v-model="inputMessage"
            :placeholder="placeholder"
            :disabled="!canChat || chat.streaming"
            class="w-full rounded-xl2 border border-line bg-surface-soft px-4 py-3 text-sm text-ink shadow-soft transition-colors placeholder:text-ink-faint hover:border-line-strong focus:border-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
          />
        </div>

        <!-- Stop (while streaming) OR Send -->
        <button
          v-if="chat.streaming"
          type="button"
          class="grid h-[2.875rem] w-[2.875rem] shrink-0 place-items-center rounded-xl2 border border-line bg-surface text-ink-soft shadow-soft transition-colors hover:border-danger/50 hover:text-danger"
          aria-label="Stop generating"
          @click="onStop"
        >
          <span class="h-3 w-3 rounded-[3px] bg-current" />
        </button>
        <button
          v-else
          type="submit"
          :disabled="!canChat || !inputMessage.trim()"
          class="btn-primary h-[2.875rem] w-[2.875rem] shrink-0 !rounded-xl2 p-0"
          aria-label="Send message"
        >
          <AppIcon name="send" class="h-5 w-5" />
        </button>
      </form>
    </div>
  </div>
</template>
