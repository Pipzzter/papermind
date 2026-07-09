<script setup lang="ts">
/**
 * QuickSwitcher — the global Ctrl/Cmd+K command palette (PRODUCT §4.15,
 * DESIGN §8). Built on AppModal (focus trap / Esc / backdrop / scroll lock).
 * Mounted ONCE in App.vue so it's reachable from every authenticated page.
 *
 * Client-side only (D6): fuzzy-filters a flat list of nav targets, loaded Spaces
 * and recent conversations — grouped Pages / Spaces / Recent conversations.
 * ↑/↓ move the selection, Enter (or click) navigates. The global hotkey fires
 * regardless of focus (so it also works while typing in a field); plain typing
 * never opens it because we only act on the Ctrl/Cmd+K combo.
 *
 * A11y: the dialog is named "Quick switcher"; the input is a combobox driving a
 * listbox of options via aria-activedescendant (no roving focus needed).
 */
import { computed, onMounted, onBeforeUnmount, ref, watch, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useMaterialsStore } from '@/stores/materials'
import { useChatStore } from '@/stores/chat'
import AppModal from '@/components/ui/AppModal.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import {
  useQuickSwitcher,
  buildPageItems,
  buildSpaceItems,
  buildConversationItems,
  filterAndGroup,
  flattenGroups,
  type SwitcherItem,
} from '@/composables/useQuickSwitcher'

const router = useRouter()
const auth = useAuthStore()
const materials = useMaterialsStore()
const chat = useChatStore()
const { isOpen, open, close, toggle } = useQuickSwitcher()

const query = ref('')
const activeIndex = ref(0)
const inputRef = ref<HTMLInputElement | null>(null)

// --- Items -------------------------------------------------------------------
const allItems = computed<SwitcherItem[]>(() => [
  ...buildPageItems(auth.user?.username),
  ...buildSpaceItems(materials.subjects),
  ...buildConversationItems(chat.conversations, materials.subjects),
])
const groups = computed(() => filterAndGroup(allItems.value, query.value))
const flat = computed(() => flattenGroups(groups.value))
const activeItem = computed(() => flat.value[activeIndex.value] ?? null)
const activeId = computed(() => activeItem.value?.id)

function indexOfId(id: string): number {
  return flat.value.findIndex((it) => it.id === id)
}

// --- Global hotkey (Ctrl/Cmd+K) ---------------------------------------------
function onGlobalKeydown(e: KeyboardEvent) {
  if ((e.key === 'k' || e.key === 'K') && (e.metaKey || e.ctrlKey)) {
    // Only meaningful for signed-in users (guests have no spaces/chats to jump
    // to and the nav pages are already visible on the marketing/auth surfaces).
    if (!auth.isAuthenticated) return
    e.preventDefault()
    toggle()
  }
}

onMounted(() => window.addEventListener('keydown', onGlobalKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onGlobalKeydown))

// --- Open/close side effects -------------------------------------------------
watch(isOpen, async (openNow) => {
  if (!openNow) return
  query.value = ''
  activeIndex.value = 0
  // Best-effort lazy load so the palette is useful even before the user has
  // visited Library/Chat this session. Errors are swallowed — Pages always work.
  if (materials.subjects.length === 0) materials.loadSubjects().catch(() => {})
  if (chat.conversations.length === 0) chat.loadAllConversations().catch(() => {})
  await nextTick()
  inputRef.value?.focus()
})

// Keep the selection in range as the filtered list changes.
watch(flat, (list) => {
  if (activeIndex.value > list.length - 1) activeIndex.value = Math.max(0, list.length - 1)
})

// --- Keyboard within the palette --------------------------------------------
function move(delta: number) {
  const n = flat.value.length
  if (n === 0) return
  activeIndex.value = (activeIndex.value + delta + n) % n
}

function selectActive() {
  if (activeItem.value) navigate(activeItem.value)
}

function navigate(item: SwitcherItem) {
  close()
  router.push(item.to)
}

function onInputKeydown(e: KeyboardEvent) {
  switch (e.key) {
    case 'ArrowDown':
      e.preventDefault()
      move(1)
      break
    case 'ArrowUp':
      e.preventDefault()
      move(-1)
      break
    case 'Home':
      e.preventDefault()
      activeIndex.value = 0
      break
    case 'End':
      e.preventDefault()
      activeIndex.value = Math.max(0, flat.value.length - 1)
      break
    case 'Enter':
      e.preventDefault()
      selectActive()
      break
  }
}
</script>

<template>
  <AppModal
    v-if="isOpen"
    title="Quick switcher"
    hide-close
    max-width-class="max-w-xl"
    @close="close"
  >
    <div class="-mt-1">
      <!-- Search input (combobox driving the listbox below) -->
      <div class="flex items-center gap-2.5 rounded-xl2 border border-line bg-surface px-3.5 py-2.5 focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/25">
        <AppIcon name="search" class="h-4 w-4 shrink-0 text-ink-muted" />
        <input
          ref="inputRef"
          v-model="query"
          type="text"
          role="combobox"
          aria-controls="quick-switcher-listbox"
          aria-expanded="true"
          aria-autocomplete="list"
          :aria-activedescendant="activeId"
          placeholder="Search pages, spaces, conversations…"
          class="min-w-0 flex-1 bg-transparent text-sm text-ink placeholder:text-ink-faint focus:outline-none"
          autocomplete="off"
          spellcheck="false"
          @keydown="onInputKeydown"
        />
        <kbd class="hidden shrink-0 rounded-md border border-line bg-surface-soft px-1.5 py-0.5 font-mono text-[0.65rem] text-ink-muted sm:block">
          Esc
        </kbd>
      </div>

      <!-- Results -->
      <div class="scroll-thin mt-3 max-h-[min(60vh,24rem)] overflow-y-auto">
        <ul
          v-if="flat.length"
          id="quick-switcher-listbox"
          role="listbox"
          aria-label="Results"
          class="space-y-3"
        >
          <li v-for="group in groups" :key="group.key" role="presentation">
            <p class="px-1 pb-1 text-[0.7rem] font-semibold uppercase tracking-wide text-ink-faint">
              {{ group.label }}
            </p>
            <ul class="space-y-0.5" role="presentation">
              <li
                v-for="item in group.items"
                :id="item.id"
                :key="item.id"
                role="option"
                :aria-selected="item.id === activeId"
              >
                <button
                  type="button"
                  class="flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left transition-colors focus-visible:outline-none"
                  :class="
                    item.id === activeId
                      ? 'bg-accent/12 text-ink'
                      : 'text-ink-soft hover:bg-surface-soft'
                  "
                  @click="navigate(item)"
                  @mousemove="activeIndex = indexOfId(item.id)"
                >
                  <span
                    class="grid h-8 w-8 shrink-0 place-items-center rounded-lg"
                    :class="item.id === activeId ? 'bg-accent/15 text-accent-ink' : 'bg-surface-soft text-ink-muted'"
                  >
                    <AppIcon :name="item.icon" class="h-4 w-4" />
                  </span>
                  <span class="min-w-0 flex-1">
                    <span class="block truncate text-sm font-medium">{{ item.label }}</span>
                    <span v-if="item.sublabel" class="block truncate text-xs text-ink-muted">
                      {{ item.sublabel }}
                    </span>
                  </span>
                  <AppIcon
                    v-if="item.id === activeId"
                    name="arrow-right"
                    class="h-4 w-4 shrink-0 text-accent-ink"
                  />
                </button>
              </li>
            </ul>
          </li>
        </ul>

        <!-- No matches -->
        <div v-else class="flex flex-col items-center px-6 py-10 text-center">
          <span class="grid h-11 w-11 place-items-center rounded-xl2 bg-surface-soft text-ink-muted">
            <AppIcon name="search" class="h-5 w-5" />
          </span>
          <p class="mt-3 text-sm text-ink-muted">No matches for “{{ query }}”.</p>
        </div>
      </div>
    </div>
  </AppModal>
</template>
