<script setup lang="ts">
/**
 * ConversationSidebar — the ChatGPT-style GLOBAL conversation list (Session 4;
 * DECISIONS D6 / CONTRACTS C6).
 *
 * Lists ALL of the caller's conversations across every space (from the chat
 * store's global `conversations`), grouped by recency (Today / Previous 7 days /
 * Older), with a search box, a "New chat" button and per-row rename/delete. Each
 * row shows the conversation title + a small space-name subtitle; the active row
 * is highlighted. Opening a row loads it AND switches the active space (the
 * parent handles the context switch on `open`). "Closing" a chat is just leaving
 * it — it stays listed; delete removes it (confirmed via ConfirmModal).
 *
 * Self-contained chrome: collapsible + a drag-to-resize right edge, both
 * persisted to localStorage so the layout survives refreshes.
 */
import { ref, computed, nextTick, onBeforeUnmount } from 'vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import ConfirmModal from '@/components/ui/ConfirmModal.vue'
import { useChatStore } from '@/stores/chat'
import { useToast } from '@/composables/useToast'
import { groupByRecency } from './conversationGrouping'
import type { ConversationSummary } from '@/types'

const emit = defineEmits<{
  /** Open a conversation: load it AND switch the active space (parent handles). */
  (e: 'open', payload: { subjectId: number; id: number }): void
  /** Start a fresh conversation in the active space (parent handles). */
  (e: 'new-chat'): void
}>()

const chat = useChatStore()
const toast = useToast()

// --- Collapse + width, persisted to localStorage ---------------------------
const COLLAPSED_KEY = 'papermind_chat_sidebar_collapsed'
const WIDTH_KEY = 'papermind_chat_sidebar_width'
const MIN_W = 220
const MAX_W = 440
const DEFAULT_W = 288

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(COLLAPSED_KEY) === '1'
  } catch {
    return false
  }
}
function readWidth(): number {
  try {
    const n = Number(localStorage.getItem(WIDTH_KEY))
    if (Number.isFinite(n) && n > 0) return Math.max(MIN_W, Math.min(MAX_W, n))
  } catch {
    /* ignore */
  }
  return DEFAULT_W
}

const collapsed = ref(readCollapsed())
const width = ref(readWidth())

function persist() {
  try {
    localStorage.setItem(COLLAPSED_KEY, collapsed.value ? '1' : '0')
    localStorage.setItem(WIDTH_KEY, String(Math.round(width.value)))
  } catch {
    /* ignore storage failures */
  }
}

function toggleCollapsed() {
  collapsed.value = !collapsed.value
  persist()
}

// --- Drag to resize (right edge) -------------------------------------------
const isDragging = ref(false)
const rootRef = ref<HTMLElement | null>(null)

function startDrag(e: MouseEvent) {
  isDragging.value = true
  e.preventDefault()
  window.addEventListener('mousemove', onDrag)
  window.addEventListener('mouseup', stopDrag)
}
function onDrag(e: MouseEvent) {
  if (!isDragging.value || !rootRef.value) return
  const left = rootRef.value.getBoundingClientRect().left
  width.value = Math.max(MIN_W, Math.min(MAX_W, e.clientX - left))
}
function stopDrag() {
  isDragging.value = false
  window.removeEventListener('mousemove', onDrag)
  window.removeEventListener('mouseup', stopDrag)
  persist()
}
function onDividerKey(e: KeyboardEvent) {
  const step = e.shiftKey ? 24 : 12
  if (e.key === 'ArrowLeft') width.value = Math.max(MIN_W, width.value - step)
  else if (e.key === 'ArrowRight') width.value = Math.min(MAX_W, width.value + step)
  else return
  e.preventDefault()
  persist()
}
onBeforeUnmount(() => {
  window.removeEventListener('mousemove', onDrag)
  window.removeEventListener('mouseup', stopDrag)
})

// --- Search + recency grouping ---------------------------------------------
const search = ref('')

const filtered = computed<ConversationSummary[]>(() => {
  const q = search.value.trim().toLowerCase()
  if (!q) return chat.conversations
  return chat.conversations.filter(
    (c) =>
      (c.title ?? '').toLowerCase().includes(q) ||
      c.subject_name.toLowerCase().includes(q),
  )
})

const groups = computed(() => groupByRecency(filtered.value))
const hasAny = computed(() => chat.conversations.length > 0)

function isActive(id: number): boolean {
  return chat.conversationId === id
}
function titleFor(c: ConversationSummary): string {
  return c.title?.trim() || 'Untitled chat'
}

/**
 * The scope chip on a row (v5 · #10). `label` is built server-side and rides
 * along in this very list payload, so there is no second fetch and no client
 * label-building here — the composer's chip and this one are the same string.
 *
 * Whole-space chats show NOTHING: they are the default, and stamping "Whole
 * space" on every row is noise that hides the rows that are actually narrowed.
 * A conversation whose folder/document was deleted arrives already degraded to
 * kind 'subject' — so it simply loses its chip, exactly like a fresh chat. That
 * is the "render it as-is" case, handled by not special-casing it.
 */
function scopeLabelFor(c: ConversationSummary): string | null {
  const scope = c.scope
  if (!scope || scope.kind === 'subject') return null
  return scope.label
}

function onOpen(c: ConversationSummary) {
  if (editingId.value !== null) return
  emit('open', { subjectId: c.subject_id, id: c.id })
}

function onNewChat() {
  emit('new-chat')
}

// --- Inline rename ----------------------------------------------------------
const editingId = ref<number | null>(null)
const editingTitle = ref('')
const editInput = ref<HTMLInputElement | null>(null)
const busyId = ref<number | null>(null)

async function startRename(c: ConversationSummary) {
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
async function commitRename(c: ConversationSummary) {
  const title = editingTitle.value.trim()
  if (!title || title === titleFor(c)) {
    cancelRename()
    return
  }
  busyId.value = c.id
  try {
    await chat.renameConversation(c.subject_id, c.id, title)
    cancelRename()
  } catch (e) {
    toast.error(e instanceof Error ? e.message : 'Rename failed.')
  } finally {
    busyId.value = null
  }
}

// --- Delete confirm ---------------------------------------------------------
const toDelete = ref<ConversationSummary | null>(null)
const deleting = ref(false)
const deleteError = ref('')

function onDelete(c: ConversationSummary) {
  deleteError.value = ''
  toDelete.value = c
}
async function confirmDelete() {
  const c = toDelete.value
  if (!c) return
  deleting.value = true
  deleteError.value = ''
  try {
    await chat.deleteConversation(c.subject_id, c.id)
    toast.success('Chat deleted')
    toDelete.value = null
  } catch (e) {
    deleteError.value = e instanceof Error ? e.message : 'Delete failed.'
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <!-- Collapsed rail -->
  <div
    v-if="collapsed"
    class="flex w-12 shrink-0 flex-col items-center gap-2 border-r border-line bg-canvas-soft/60 py-3"
  >
    <button
      type="button"
      class="grid h-9 w-9 place-items-center rounded-lg text-ink-soft transition-colors hover:bg-surface-soft hover:text-ink"
      title="Expand chat list"
      aria-label="Expand chat list"
      @click="toggleCollapsed"
    >
      <AppIcon name="panel-left" class="h-5 w-5" />
    </button>
    <button
      type="button"
      class="grid h-9 w-9 place-items-center rounded-lg text-accent-soft transition-colors hover:bg-surface-soft"
      title="New chat"
      aria-label="New chat"
      @click="onNewChat"
    >
      <AppIcon name="plus" class="h-5 w-5" />
    </button>
  </div>

  <!-- Expanded sidebar -->
  <div
    v-else
    ref="rootRef"
    class="relative flex shrink-0 flex-col border-r border-line bg-canvas-soft/60"
    :style="{ width: `${width}px` }"
  >
    <!-- Header -->
    <div class="flex shrink-0 items-center justify-between gap-2 px-3 py-3">
      <h2 class="flex min-w-0 items-center gap-2 text-sm font-semibold text-ink">
        <AppIcon name="chat" class="h-4 w-4 shrink-0 text-accent-soft" />
        <span class="truncate">Chats</span>
      </h2>
      <button
        type="button"
        class="grid h-7 w-7 shrink-0 place-items-center rounded-lg text-ink-faint transition-colors hover:bg-surface-soft hover:text-ink"
        title="Collapse chat list"
        aria-label="Collapse chat list"
        @click="toggleCollapsed"
      >
        <AppIcon name="panel-left" class="h-4 w-4" />
      </button>
    </div>

    <!-- New chat -->
    <div class="shrink-0 px-3 pb-2">
      <button type="button" class="btn-primary w-full justify-center px-3 py-2 text-sm" @click="onNewChat">
        <AppIcon name="plus" class="h-4 w-4" />
        New chat
      </button>
    </div>

    <!-- Search -->
    <div class="shrink-0 px-3 pb-2">
      <div class="relative">
        <AppIcon
          name="search"
          class="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-faint"
        />
        <input
          v-model="search"
          type="search"
          placeholder="Search chats…"
          aria-label="Search chats"
          class="w-full rounded-lg border border-line bg-surface-soft py-1.5 pl-8 pr-2.5 text-sm text-ink shadow-soft transition-colors placeholder:text-ink-faint hover:border-line-strong focus:border-accent focus:outline-none"
        />
      </div>
    </div>

    <!-- List -->
    <div class="scroll-thin min-h-0 flex-1 overflow-y-auto px-2 pb-3">
      <!-- Empty: no conversations at all -->
      <div v-if="!hasAny" class="flex flex-col items-center px-4 py-10 text-center">
        <span
          class="grid h-11 w-11 place-items-center rounded-xl border border-line bg-surface text-ink-muted"
        >
          <AppIcon name="chat" class="h-5 w-5" />
        </span>
        <p class="mt-3 text-sm text-ink-muted">No chats yet.</p>
        <p class="mt-1 max-w-[15rem] text-xs text-ink-faint">
          Start a new chat and pick a Space to ask about its materials.
        </p>
      </div>

      <!-- Search returned nothing -->
      <div
        v-else-if="groups.length === 0"
        class="px-4 py-8 text-center text-sm text-ink-muted"
      >
        No chats match “{{ search.trim() }}”.
      </div>

      <!-- Recency groups -->
      <div v-for="group in groups" :key="group.key" class="mb-2">
        <h3 class="px-2 pb-1 pt-2 text-[0.7rem] font-semibold uppercase tracking-wide text-ink-faint">
          {{ group.label }}
        </h3>
        <ul class="space-y-0.5">
          <li v-for="c in group.items" :key="c.id">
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

              <!-- Row (title + space subtitle + actions) -->
              <template v-else>
                <button
                  type="button"
                  class="flex min-w-0 flex-1 flex-col gap-0.5 py-1.5 pl-2.5 text-left"
                  :aria-pressed="isActive(c.id)"
                  :title="titleFor(c)"
                  @click="onOpen(c)"
                  @dblclick="startRename(c)"
                >
                  <span
                    class="truncate text-sm text-ink-soft group-hover/conv:text-ink"
                    :class="isActive(c.id) ? '!text-ink' : ''"
                  >
                    {{ titleFor(c) }}
                  </span>
                  <span class="flex min-w-0 items-center gap-1 text-[0.7rem] text-ink-faint">
                    <AppIcon name="layers" class="h-3 w-3 shrink-0" />
                    <span class="truncate">{{ c.subject_name }}</span>
                  </span>
                  <!-- Scope chip: only for narrowed chats (see scopeLabelFor). -->
                  <span
                    v-if="scopeLabelFor(c)"
                    class="flex min-w-0 max-w-full items-center gap-1 self-start rounded-md bg-accent/10 px-1.5 py-0.5 text-[0.65rem] text-accent-ink"
                    data-testid="conversation-scope-chip"
                  >
                    <AppIcon name="scope" class="h-2.5 w-2.5 shrink-0" />
                    <span class="truncate">{{ scopeLabelFor(c) }}</span>
                  </span>
                </button>

                <div
                  class="flex shrink-0 items-center gap-0.5 opacity-0 transition-opacity focus-within:opacity-100 group-hover/conv:opacity-100"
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
    </div>

    <!-- Resize handle (right edge) -->
    <div
      class="group/divider absolute inset-y-0 -right-1 w-2 cursor-col-resize touch-none"
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize chat list"
      tabindex="0"
      @mousedown="startDrag"
      @keydown="onDividerKey"
    >
      <span
        class="absolute inset-y-0 left-1 w-px transition-colors"
        :class="isDragging ? 'bg-accent' : 'bg-transparent group-hover/divider:bg-accent/50'"
      />
    </div>

    <!-- Delete confirm -->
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
