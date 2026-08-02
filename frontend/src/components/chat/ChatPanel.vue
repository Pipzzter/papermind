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
 * SCOPE (v5 · #10): there is now exactly ONE send path. The composer used to
 * pick its endpoint from `pageContext` — i.e. from whether *any* document
 * happened to be open in the viewer — so opening a document to read it hijacked
 * the composer into page-question mode with nothing on screen to say so. That
 * inference is gone. <ChatScopeBar> renders the user's explicit `ChatScope`
 * above the input, and `chatApi.streamMessage` alone maps scope.kind onto an
 * endpoint (ORCHESTRATOR C4). Submitting always emits `send`.
 *
 * A 403 (no AI key at all) raises `chat.needsKey`, surfaced as an inline banner
 * linking to Settings (mirrors the upload flow's pattern).
 *
 * PROVIDER (v4): the composer owns a per-request provider override and sends it
 * with every emit — including `retry`, so re-running a failed turn re-uses the
 * model the user picked rather than silently reverting to the account default.
 * `null` means "use my account default"; <ProviderPicker> renders nothing at all
 * unless the user actually has two providers to choose between.
 */
import { ref, computed, watch, nextTick } from 'vue'
import { useChatStore } from '@/stores/chat'
import { renderMarkdown } from './markdown'
import MessageBubble from './MessageBubble.vue'
import ThinkingIndicator from './ThinkingIndicator.vue'
import ChatScopeBar from './ChatScopeBar.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import ProviderPicker from '@/components/ui/ProviderPicker.vue'
import {
  WHOLE_SPACE_SCOPE,
  type AiProvider,
  type ChatScope,
  type DocumentInfo,
  type Folder,
  type SourceReference,
} from '@/types'

const props = withDefaults(
  defineProps<{
    /** Whether a chat context (subject/folder) is selected. */
    hasContext: boolean
    /** Heading label for the empty state (subject or folder name). */
    contextLabel: string | null
    /** The explicit, user-chosen scope of the next turn (v5 · #10). */
    scope?: ChatScope
    /** Folders of the active Space, offered in the scope picker. */
    folders?: Folder[]
    /** Documents of the active Space, offered in the scope picker. */
    documents?: DocumentInfo[]
    /** Document open in the viewer — powers the "Focus …" offer + `page` scope. */
    openDocument?: DocumentInfo | null
    /** 0-based page shown in the viewer. */
    openPage?: number
    /**
     * True when the active Space has finished loading but has ZERO completed
     * (indexed) documents. Surfaces a helpful "add some" hint instead of letting
     * the model silently answer "No relevant sources found." (Session 4 edge state.)
     */
    noIndexedMaterials?: boolean
  }>(),
  {
    scope: () => ({ ...WHOLE_SPACE_SCOPE }),
    folders: () => [],
    documents: () => [],
    openDocument: null,
    openPage: 0,
    noIndexedMaterials: false,
  },
)

const emit = defineEmits<{
  (e: 'send', message: string, provider: AiProvider | null): void
  /** A citation button was clicked — jump the viewer to that source's page. */
  (e: 'cite', source: SourceReference): void
  /** The user picked a different scope in the bar above the composer. */
  (e: 'update:scope', scope: ChatScope): void
  /** Retry a failed assistant turn — re-send the last user message. */
  (e: 'retry', provider: AiProvider | null): void
  /** "Add material" pressed from the empty-materials hint. */
  (e: 'add-material'): void
}>()

const chat = useChatStore()

const inputMessage = ref('')
/** Per-request provider override; null = use the account default. */
const provider = ref<AiProvider | null>(null)
const messagesContainer = ref<HTMLElement | null>(null)
const inputRef = ref<HTMLInputElement | null>(null)

/**
 * Composer usable once a Space is selected. A `page` scope is self-sufficient
 * (POST /chat/page carries its own document id), so it also unlocks the input
 * when a document was opened without picking its Space in the tree first.
 */
const canChat = computed(() => props.hasContext || props.scope.kind === 'page')
/** True when the current turn will go to the vision agent (POST /chat/page). */
const isPageScope = computed(() => props.scope.kind === 'page')
/** Show the "thinking" dots only before the first streamed delta. */
const showThinking = computed(() => chat.streaming && !chat.streamStarted)

/**
 * Messages to render. The store pushes an EMPTY assistant placeholder the moment
 * a turn starts so deltas have somewhere to land, but an empty assistant message
 * still draws its full chrome (avatar + bordered bubble). Rendering it next to
 * the ThinkingIndicator put two assistant elements on screen at once, which
 * reads as a duplicated message — so hide the placeholder until its first token
 * arrives; the indicator already stands in for it.
 */
const visibleMessages = computed(() => {
  const msgs = chat.messages
  const last = msgs[msgs.length - 1]
  if (chat.streaming && last?.role === 'assistant' && last.content === '') {
    return msgs.slice(0, -1)
  }
  return msgs
})

const placeholder = computed(() => {
  if (!canChat.value) return 'Select a Space to start chatting.'
  if (props.scope.kind === 'subject') return 'Ask anything about this space…'
  return `Ask about ${props.scope.label}…`
})

/** Render an assistant message's markdown + citations (memoised per call). */
function rendered(content: string, sources?: SourceReference[] | null): string {
  return renderMarkdown(content, sources)
}

function onSubmit() {
  const text = inputMessage.value.trim()
  if (!text || !canChat.value || chat.streaming) return
  inputMessage.value = ''
  // ONE path. The endpoint is a function of `scope.kind` and nothing else — no
  // more "a document is open, so you must have meant page mode".
  emit('send', text, provider.value)
}

function onStop() {
  chat.abort()
}

async function scrollToBottom() {
  await nextTick()
  const el = messagesContainer.value
  if (el) el.scrollTop = el.scrollHeight
}

/** Put the caret in the composer — the viewer's "Ask about this page" hands off here. */
async function focusComposer() {
  await nextTick()
  inputRef.value?.focus()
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

defineExpose({ scrollToBottom, focusComposer })
</script>

<template>
  <div class="flex h-full flex-col">
    <!-- Messages -->
    <div
      ref="messagesContainer"
      class="scroll-thin flex-1 space-y-5 overflow-y-auto px-4 py-6 sm:px-6"
    >
      <!-- No context + nothing page-scoped -->
      <div
        v-if="!canChat"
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
        v-else-if="noIndexedMaterials && !isPageScope && chat.messages.length === 0"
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
          <template v-if="scope.kind !== 'subject'">Ask about {{ scope.label }}</template>
          <template v-else-if="contextLabel">Ask about {{ contextLabel }}</template>
          <template v-else>Ask about this document</template>
        </h2>
        <p class="mt-2 max-w-sm text-sm text-ink-muted">
          <template v-if="isPageScope">
            PaperMind reads this page as an image and answers from what is on it.
          </template>
          <template v-else>
            PaperMind searches the selected materials and answers with citations you can open.
          </template>
        </p>
      </div>

      <!-- Conversation -->
      <template v-else>
        <MessageBubble
          v-for="msg in visibleMessages"
          :key="msg.id"
          :message="msg"
          :rendered-html="msg.role === 'assistant' ? rendered(msg.content, msg.sources) : undefined"
          @cite="(s) => emit('cite', s)"
          @retry="emit('retry', provider)"
        />
      </template>

      <ThinkingIndicator v-if="showThinking" class="animate-fade-up" />
    </div>

    <!-- Composer -->
    <div class="shrink-0 border-t border-line bg-canvas-soft/60 px-4 py-3.5 sm:px-6">
      <!-- No AI key (403): actionable inline banner (matches upload flow). -->
      <div
        v-if="chat.needsKey"
        class="mb-2.5 rounded-lg border border-accent/50 bg-accent/10 px-3 py-2.5 text-xs text-accent-ink"
      >
        <div class="flex items-start gap-2">
          <AppIcon name="key" class="mt-0.5 h-4 w-4 shrink-0" />
          <div class="min-w-0 flex-1">
            <p class="font-semibold text-ink">AI API key required</p>
            <p class="mt-0.5 text-accent-ink/90">
              Chatting with your materials needs an AI API key in your settings.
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

      <!-- Scope chip + picker. Always visible, never empty — invisible scope
           was half of report #10. -->
      <ChatScopeBar
        :scope="scope"
        :folders="folders"
        :documents="documents"
        :open-document="openDocument"
        :open-page="openPage"
        :disabled="chat.streaming"
        @update:scope="(s) => emit('update:scope', s)"
      />

      <!-- Per-request model choice. Renders nothing unless the user has 2+
           providers, so single-key accounts see no extra chrome. -->
      <ProviderPicker v-model="provider" :disabled="chat.streaming" class="mb-2.5" />

      <form class="flex items-end gap-2.5" @submit.prevent="onSubmit">
        <div class="relative flex-1">
          <input
            ref="inputRef"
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
