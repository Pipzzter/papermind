/**
 * useTheme — the Paper & Ink theme controller (CONTRACTS C6 / DESIGN §2).
 *
 * Singleton module state (theme is app-global, not per-component):
 *   const { theme, resolved, setTheme } = useTheme()
 *   theme      -> Ref<'light' | 'dark' | 'system'>   (the user's preference)
 *   resolved   -> ComputedRef<'light' | 'dark'>       (system resolved to a concrete theme)
 *   setTheme(t)                                        (persist + apply)
 *
 * Behavior:
 * - Preference persists to `localStorage['papermind_theme']`; default `'system'`.
 * - `'system'` resolves via `matchMedia('(prefers-color-scheme: dark)')` and
 *   reacts live to OS theme changes.
 * - Applies/removes `data-theme="dark"` on <html> (imperatively — no reactive
 *   watcher, so there are no "watch outside setup" surprises). The inline FOUC
 *   guard in index.html applies the same class before paint; this keeps it in
 *   sync afterwards.
 */
import { computed, ref, type ComputedRef, type Ref } from 'vue'

export type ThemePref = 'light' | 'dark' | 'system'
export type ResolvedTheme = 'light' | 'dark'

/** localStorage key — MUST match the inline FOUC guard in index.html. */
export const THEME_STORAGE_KEY = 'papermind_theme'

const SYSTEM_QUERY = '(prefers-color-scheme: dark)'

function readStoredPreference(): ThemePref {
  try {
    const v = localStorage.getItem(THEME_STORAGE_KEY)
    if (v === 'light' || v === 'dark' || v === 'system') return v
  } catch {
    /* localStorage may be unavailable (private mode) — fall through */
  }
  return 'system'
}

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

// --- Singleton reactive state -------------------------------------------------
const theme = ref<ThemePref>(readStoredPreference())
const systemDark = ref<boolean>(systemPrefersDark())

const resolved: ComputedRef<ResolvedTheme> = computed(() =>
  theme.value === 'system' ? (systemDark.value ? 'dark' : 'light') : theme.value,
)

function applyResolved(): void {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  if (resolved.value === 'dark') {
    root.dataset.theme = 'dark'
  } else {
    delete root.dataset.theme
  }
}

function persist(pref: ThemePref): void {
  try {
    localStorage.setItem(THEME_STORAGE_KEY, pref)
  } catch {
    /* ignore storage failures */
  }
}

// --- One-time wiring (system listener + initial apply) ------------------------
let initialized = false
function ensureInitialized(): void {
  if (initialized) return
  initialized = true
  applyResolved()
  try {
    const mq = window.matchMedia(SYSTEM_QUERY)
    const onChange = (e: MediaQueryListEvent) => {
      systemDark.value = e.matches
      applyResolved()
    }
    if (typeof mq.addEventListener === 'function') {
      mq.addEventListener('change', onChange)
    } else if (typeof mq.addListener === 'function') {
      // Safari < 14 / older engines.
      mq.addListener(onChange)
    }
  } catch {
    /* matchMedia unavailable — theme still works, it just won't react to OS changes */
  }
}

function setTheme(pref: ThemePref): void {
  theme.value = pref
  persist(pref)
  // Re-sample the system in case it changed while an explicit override was active.
  systemDark.value = systemPrefersDark()
  applyResolved()
}

export function useTheme(): {
  theme: Ref<ThemePref>
  resolved: ComputedRef<ResolvedTheme>
  setTheme: (pref: ThemePref) => void
} {
  ensureInitialized()
  return { theme, resolved, setTheme }
}
