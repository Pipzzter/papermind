/**
 * useQuickSwitcher — global Ctrl/Cmd+K command palette state + pure filter logic
 * (PRODUCT §4.15, DESIGN §8, DECISIONS D6). Client-side only — no search
 * endpoint in v3: the palette navigates over static nav targets, the caller's
 * loaded Spaces, and their recent conversations.
 *
 * The open/close state is a module-level singleton (the palette is mounted once
 * in App.vue). The item-building + fuzzy-filter helpers are pure and exported so
 * they can be unit-tested without mounting anything.
 */
import { ref } from 'vue'
import type { ConversationSummary, Subject } from '@/types'

// --- Types -------------------------------------------------------------------
export type SwitcherGroupKey = 'pages' | 'spaces' | 'conversations'
/** Icons used by switcher rows (a subset of AppIcon's names). */
export type SwitcherIcon = 'home' | 'layers' | 'chat' | 'settings' | 'user' | 'book'

export interface SwitcherItem {
  /** Stable id (also used as the aria option id). */
  id: string
  label: string
  /** Optional secondary text (e.g. a conversation's Space name). */
  sublabel?: string
  /** Router target as a string path (so it builds even before S4's /space route). */
  to: string
  icon: SwitcherIcon
  group: SwitcherGroupKey
}

export interface SwitcherGroup {
  key: SwitcherGroupKey
  label: string
  items: SwitcherItem[]
}

const GROUP_LABELS: Record<SwitcherGroupKey, string> = {
  pages: 'Pages',
  spaces: 'Spaces',
  conversations: 'Recent conversations',
}
/** Fixed display order for the groups. */
const GROUP_ORDER: SwitcherGroupKey[] = ['pages', 'spaces', 'conversations']

// --- Singleton open state ----------------------------------------------------
const isOpen = ref(false)
function open(): void {
  isOpen.value = true
}
function close(): void {
  isOpen.value = false
}
function toggle(): void {
  isOpen.value = !isOpen.value
}

// --- Item building (pure) ----------------------------------------------------
/**
 * The always-present navigation targets — the three destinations of the v4 shell
 * (Home / Discover / Chat) plus Settings. "View as public" needs a handle — it
 * is the same phrase the user menu, the identity card and the settings page use
 * for this door (v5, reports #2/#6), so the switcher is not the one surface that
 * calls it something else.
 * Learn is no longer a page: it lives inside a Space, so there is no Study entry.
 */
export function buildPageItems(username?: string | null): SwitcherItem[] {
  const items: SwitcherItem[] = [
    { id: 'page-home', label: 'Home', to: '/', icon: 'home', group: 'pages' },
    { id: 'page-library', label: 'Discover', to: '/library', icon: 'layers', group: 'pages' },
    { id: 'page-chat', label: 'Chat', to: '/chat', icon: 'chat', group: 'pages' },
    { id: 'page-settings', label: 'Settings', to: '/settings', icon: 'settings', group: 'pages' },
  ]
  if (username) {
    items.push({
      id: 'page-profile',
      label: 'View as public',
      to: `/u/${username}`,
      icon: 'user',
      group: 'pages',
    })
  }
  return items
}

/** One item per loaded Space -> the canonical Space page (Session 4's route). */
export function buildSpaceItems(subjects: readonly Subject[]): SwitcherItem[] {
  return (subjects ?? []).map((s) => ({
    id: `space-${s.id}`,
    label: s.name,
    sublabel: s.is_global ? 'Public space' : 'Private space',
    to: s.owner_username ? `/space/${s.owner_username}/${s.slug}` : '/library',
    icon: 'book',
    group: 'spaces',
  }))
}

/** One item per recent conversation -> open it in chat (owner-scoped + ?c=). */
export function buildConversationItems(
  conversations: readonly ConversationSummary[],
  subjects: readonly Subject[],
): SwitcherItem[] {
  const byId = new Map<number, Subject>()
  for (const s of subjects ?? []) byId.set(s.id, s)
  return (conversations ?? []).map((c) => {
    const subject = byId.get(c.subject_id)
    const to = subject?.owner_username
      ? `/chat/${subject.owner_username}/${subject.slug}?c=${c.id}`
      : '/chat'
    return {
      id: `conv-${c.id}`,
      label: c.title || 'Untitled chat',
      sublabel: c.subject_name,
      to,
      icon: 'chat',
      group: 'conversations',
    }
  })
}

// --- Fuzzy filter (pure) -----------------------------------------------------
/**
 * Subsequence fuzzy match: every char of `query` appears in `text` in order
 * (case-insensitive). An empty query matches everything.
 */
export function fuzzyMatch(query: string, text: string): boolean {
  const q = query.trim().toLowerCase()
  if (!q) return true
  const t = text.toLowerCase()
  let i = 0
  for (const ch of t) {
    if (ch === q[i]) i++
    if (i === q.length) return true
  }
  return i === q.length
}

/** True when the query matches the item's label or sublabel. */
function itemMatches(item: SwitcherItem, query: string): boolean {
  return fuzzyMatch(query, item.label) || (!!item.sublabel && fuzzyMatch(query, item.sublabel))
}

/**
 * Filter items by the query, then group them in the fixed group order (empty
 * groups omitted). Order within a group is preserved from the input.
 */
export function filterAndGroup(items: readonly SwitcherItem[], query: string): SwitcherGroup[] {
  const matched = items.filter((it) => itemMatches(it, query))
  const groups: SwitcherGroup[] = []
  for (const key of GROUP_ORDER) {
    const groupItems = matched.filter((it) => it.group === key)
    if (groupItems.length) groups.push({ key, label: GROUP_LABELS[key], items: groupItems })
  }
  return groups
}

/** Flatten grouped results back to a single ordered list (for ↑/↓ nav). */
export function flattenGroups(groups: readonly SwitcherGroup[]): SwitcherItem[] {
  return groups.flatMap((g) => g.items)
}

export function useQuickSwitcher() {
  return { isOpen, open, close, toggle }
}
