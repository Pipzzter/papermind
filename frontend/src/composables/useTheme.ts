/**
 * useTheme — the Paper & Ink theme controller (v4 ORCHESTRATOR C6).
 *
 * Singleton module state (theme is app-global, not per-component):
 *   const { theme, resolved, setTheme } = useTheme()
 *   theme      -> Ref<'light' | 'dark'>            (the user's choice)
 *   resolved   -> ComputedRef<'light' | 'dark'>    (kept for back-compat; === theme)
 *   setTheme(t)                                     (persist + apply)
 *
 * Behaviour (v4 — the "System" option is gone):
 * - The preference is ALWAYS a concrete 'light' | 'dark', persisted to
 *   `localStorage['papermind_theme']`.
 * - With nothing stored (or a legacy `'system'` value) we read
 *   `prefers-color-scheme` EXACTLY ONCE to seed/migrate, then write the concrete
 *   value back. There is no live `matchMedia('change')` listener any more: once
 *   the user has a theme, only the toggle changes it.
 * - Applies/removes `data-theme="dark"` on <html> imperatively (no watcher, so
 *   there are no "watch outside setup" surprises). The inline FOUC guard in
 *   index.html applies the same rules before paint; this keeps it in sync.
 */
import { computed, ref, type ComputedRef, type Ref } from 'vue'

export type ThemePref = 'light' | 'dark'
/** Alias kept so importers of the old two-type API keep compiling. */
export type ResolvedTheme = ThemePref

/** localStorage key — MUST match the inline FOUC guard in index.html. */
export const THEME_STORAGE_KEY = 'papermind_theme'

const SYSTEM_QUERY = '(prefers-color-scheme: dark)'

function systemPrefersDark(): boolean {
  try {
    return (
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia(SYSTEM_QUERY).matches
    )
  } catch {
    return false
  }
}

function persist(pref: ThemePref): void {
  try {
    localStorage.setItem(THEME_STORAGE_KEY, pref)
  } catch {
    /* localStorage may be unavailable (private mode) — ignore */
  }
}

/**
 * Initial preference: a stored 'light'/'dark' wins. Anything else (absent, or a
 * legacy 'system') is resolved ONCE against the OS and written back, so the
 * media query is never consulted again.
 */
function initialPreference(): ThemePref {
  let stored: string | null = null
  try {
    stored = localStorage.getItem(THEME_STORAGE_KEY)
  } catch {
    /* fall through to the OS seed */
  }
  if (stored === 'light' || stored === 'dark') return stored

  const seeded: ThemePref = systemPrefersDark() ? 'dark' : 'light'
  persist(seeded)
  return seeded
}

// --- Singleton reactive state -------------------------------------------------
const theme = ref<ThemePref>(initialPreference())

/** Back-compat: the preference IS the resolved theme now (no 'system'). */
const resolved: ComputedRef<ResolvedTheme> = computed(() => theme.value)

function applyTheme(): void {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  if (theme.value === 'dark') {
    root.dataset.theme = 'dark'
  } else {
    delete root.dataset.theme
  }
}

// --- One-time wiring (initial apply) -----------------------------------------
let initialized = false
function ensureInitialized(): void {
  if (initialized) return
  initialized = true
  applyTheme()
}

function setTheme(pref: ThemePref): void {
  theme.value = pref
  persist(pref)
  applyTheme()
}

export function useTheme(): {
  theme: Ref<ThemePref>
  resolved: ComputedRef<ResolvedTheme>
  setTheme: (pref: ThemePref) => void
} {
  ensureInitialized()
  return { theme, resolved, setTheme }
}
