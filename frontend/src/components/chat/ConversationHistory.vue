<script setup lang="ts">
/**
 * Conversation history panel for the chat sidebar.
 *
 * Lists the caller's own conversations for the active subject (newest first,
 * from the chat store's per-subject cache), highlighting the open one. Supports:
 *  - "New chat" (clears the pane, starts a fresh conversation),
 *  - click a row to load + continue that conversation,
 *  - inline rename (double-click the title or the edit action),
 *  - delete with a confirm.
 *
 * All data + mutations flow through the Pinia chat store; this component is
 * purely presentational + local edit state. The parent passes the active
 * subject id and reacts to `open` / `new-chat` so it can scroll / focus.
 */
import { ref, computed, nextTick } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import ConfirmModal from '@/components/ui/ConfirmModal.vue'
import { useChatStore } from '@/stores/chat'
import type { ConversationInfo } from '@/types'

const props = defineProps<{
  /** Subject whose conversations are shown. */
  subjectId: number
}>()

const emit = defineEmits<{
  /** A conversation row was chosen — parent may scroll the pane into view. */
  (e: 'open', id: number): void
  /** "New chat" pressed — parent may focus the composer. */
  (e: 'new-chat'): void
}>()

const chat = useChatStore()

const conversations = computed<ConversationInfo[]>(() =>
  chat.conversationsFor(props.subjectId),
)

/** Busy flag while a rename/delete request is in flight (per row). */
const busyId = ref<number | null>(null)
const actionError = ref('')

// --- Inline rename state ---
const editingId = ref<number | null>(null)
const editingTitle = ref('')
const editInput = ref<HTMLInputElement | null>(null)

function isActive(id: number): boolean {
  return chat.conversationId === id
}

/** Human title for a row (fallback for conversations with no title yet). */
function titleFor(c: ConversationInfo): string {
  return c.title?.trim() || 'Untitled chat'
}

function onNewChat() {
  chat.newChat(props.subjectId)
  emit('new-chat')
}

async function onOpen(id: number) {
  if (editingId.value !== null) return // don't navigate while editing
  actionError.value = ''
  try {
    await chat.openConversation(props.subjectId, id)
    emit('open', id)
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : 'Failed to open conversation.'
  }
}

async function startRename(c: ConversationInfo) {
  editingId.value = c.id
  editingTitle.value = titleFor(c)
  await nextTick()
  editInput.value?.focus()
  editInput.value?.select()
}

function cancelRename() {
  editingId.value = null
  editingTitle.value = ''
}

async function commitRename(c: ConversationInfo) {
  const title = editingTitle.value.trim()
  // No-op on empty or unchanged titles — just close the editor.
  if (!title || title === titleFor(c)) {
    cancelRename()
    return
  }
  busyId.value = c.id
  actionError.value = ''
  try {
    await chat.renameConversation(props.subjectId, c.id, title)
    cancelRename()
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : 'Rename failed.'
  } finally {
    busyId.value = null
  }
}

// --- Delete confirm (styled modal; replaces window.confirm) ---
const toDelete = ref<ConversationInfo | null>(null)
const deleting = ref(false)
const deleteError = ref('')

function onDelete(c: ConversationInfo) {
  deleteError.value = ''
  toDelete.value = c
}

async function confirmDelete() {
  const c = toDelete.value
  if (!c) return
  deleting.value = true
  deleteError.value = ''
  try {
    await chat.deleteConversation(props.subjectId, c.id)
    toDelete.value = null
  } catch (e) {
    deleteError.value = e instanceof Error ? e.message : 'Delete failed.'
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div class="flex h-full flex-col">
    <!-- Header + New chat -->
    <div
      class="flex shrink-0 items-center justify-between gap-2 border-b border-line bg-canvas-soft/60 px-4 py-3"
    >
      <h3 class="flex min-w-0 items-center gap-2 text-sm font-semibold text-ink">
        <AppIcon name="chat" class="h-4 w-4 shrink-0 text-accent-soft" />
        <span class="truncate">Chats</span>
      </h3>
      <button type="button" class="btn-ghost shrink-0 px-3 py-1.5 text-xs" @click="onNewChat">
        <AppIcon name="plus" class="h-3.5 w-3.5" />
        New chat
      </button>
    </div>

    <!-- Action error -->
    <div
      v-if="actionError"
      class="mx-3 mt-2.5 flex items-start gap-2 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-xs text-danger"
    >
      <AppIcon name="alert" class="mt-0.5 h-3.5 w-3.5 shrink-0" />
      <span class="min-w-0 flex-1">{{ actionError }}</span>
      <button
        type="button"
        class="shrink-0 font-medium underline underline-offset-2"
        @click="actionError = ''"
      >
        Dismiss
      </button>
    </div>

    <!-- List -->
    <div class="scroll-thin flex-1 overflow-y-auto px-2 py-2">
      <div
        v-if="conversations.length === 0"
        class="flex flex-col items-center px-6 py-10 text-center"
      >
        <span
          class="grid h-11 w-11 place-items-center rounded-xl border border-line bg-surface text-ink-muted"
        >
          <AppIcon name="chat" class="h-5 w-5" />
        </span>
        <p class="mt-3 text-sm text-ink-muted">No chats yet.</p>
        <p class="mt-1 max-w-[14rem] text-xs text-ink-faint">
          Ask a question below to start your first conversation.
        </p>
      </div>

      <ul v-else class="space-y-1">
        <li v-for="c in conversations" :key="c.id">
          <div
            class="group/conv relative flex items-center gap-1 rounded-lg pr-1 transition-colors"
            :class="
              isActive(c.id)
                ? 'bg-accent/15 ring-1 ring-inset ring-accent/40'
                : 'hover:bg-surface-soft'
            "
          >
            <!-- Inline rename editor -->
            <form
              v-if="editingId === c.id"
              class="flex min-w-0 flex-1 items-center gap-1 py-1 pl-2"
              @submit.prevent="commitRename(c)"
            >
              <input
                ref="editInput"
                v-model="editingTitle"
                type="text"
                maxlength="512"
                class="min-w-0 flex-1 rounded-md border border-accent bg-surface px-2 py-1 text-sm text-ink focus:outline-none"
                @keydown.esc.prevent="cancelRename()"
                @blur="commitRename(c)"
              />
              <button
                type="submit"
                class="grid h-6 w-6 shrink-0 place-items-center rounded text-accent-soft hover:bg-surface-hover"
                aria-label="Save title"
              >
                <AppIcon name="check" class="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                class="grid h-6 w-6 shrink-0 place-items-center rounded text-ink-faint hover:bg-surface-hover"
                aria-label="Cancel rename"
                @mousedown.prevent="cancelRename()"
              >
                <AppIcon name="close" class="h-3.5 w-3.5" />
              </button>
            </form>

            <!-- Row (title button + actions) -->
            <template v-else>
              <button
                type="button"
                class="flex min-w-0 flex-1 items-center gap-2 py-2 pl-2.5 text-left"
                :aria-pressed="isActive(c.id)"
                :title="titleFor(c)"
                @click="onOpen(c.id)"
                @dblclick="startRename(c)"
              >
                <AppIcon
                  name="chat"
                  class="h-4 w-4 shrink-0"
                  :class="isActive(c.id) ? 'text-accent-soft' : 'text-ink-faint'"
                />
                <span
                  class="truncate text-sm text-ink-soft group-hover/conv:text-ink"
                  :class="isActive(c.id) ? '!text-ink' : ''"
                >
                  {{ titleFor(c) }}
                </span>
              </button>

              <div
                class="flex shrink-0 items-center gap-0.5 opacity-0 transition-opacity group-hover/conv:opacity-100 focus-within:opacity-100"
              >
                <AppIcon
                  v-if="busyId === c.id"
                  name="spinner"
                  class="mx-1.5 h-3.5 w-3.5 animate-spin text-accent-soft"
                />
                <template v-else>
                  <button
                    type="button"
                    class="grid h-6 w-6 place-items-center rounded text-ink-faint transition-colors hover:bg-surface-hover hover:text-accent-soft"
                    title="Rename chat"
                    aria-label="Rename chat"
                    @click.stop="startRename(c)"
                  >
                    <AppIcon name="edit" class="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    class="grid h-6 w-6 place-items-center rounded text-ink-faint transition-colors hover:bg-surface-hover hover:text-danger"
                    title="Delete chat"
                    aria-label="Delete chat"
                    @click.stop="onDelete(c)"
                  >
                    <AppIcon name="trash" class="h-3.5 w-3.5" />
                  </button>
                </template>
              </div>
            </template>
          </div>
        </li>
      </ul>
    </div>

    <!-- Delete confirm (styled; replaces window.confirm) -->
    <ConfirmModal
      v-if="toDelete"
      :title="`Delete “${titleFor(toDelete)}”?`"
      message="This permanently deletes the conversation. This cannot be undone."
      confirm-label="Delete chat"
      danger
      :loading="deleting"
      :error="deleteError"
      @confirm="confirmDelete"
      @cancel="toDelete = null"
    />
  </div>
</template>
