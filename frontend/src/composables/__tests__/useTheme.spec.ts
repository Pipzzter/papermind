import { describe, it, expect, beforeEach, vi } from 'vitest'

/**
 * useTheme is a module-level singleton, so each test resets the module registry
 * and re-imports it fresh (after installing a matchMedia mock + localStorage
 * state) to get independent state.
 */

interface MockMql {
  matches: boolean
  media: string
  addEventListener: (type: string, cb: (e: MediaQueryListEvent) => void) => void
  removeEventListener: ReturnType<typeof vi.fn>
  addListener: (cb: (e: MediaQueryListEvent) => void) => void
  removeListener: ReturnType<typeof vi.fn>
  dispatch: (next: boolean) => void
}

function mockMatchMedia(matches: boolean): MockMql {
  const listeners: Array<(e: MediaQueryListEvent) => void> = []
  const mql: MockMql = {
    matches,
    media: '(prefers-color-scheme: dark)',
    addEventListener: (_type, cb) => listeners.push(cb),
    removeEventListener: vi.fn(),
    addListener: (cb) => listeners.push(cb),
    removeListener: vi.fn(),
    dispatch(next: boolean) {
      mql.matches = next
      listeners.forEach((cb) => cb({ matches: next } as MediaQueryListEvent))
    },
  }
  window.matchMedia = vi.fn().mockReturnValue(mql) as unknown as typeof window.matchMedia
  return mql
}

async function loadUseTheme() {
  vi.resetModules()
  return (await import('../useTheme')).useTheme
}

beforeEach(() => {
  localStorage.clear()
  document.documentElement.removeAttribute('data-theme')
})

describe('useTheme', () => {
  it('defaults to system and applies data-theme=dark when the OS prefers dark', async () => {
    mockMatchMedia(true)
    const useTheme = await loadUseTheme()
    const { theme, resolved } = useTheme()
    expect(theme.value).toBe('system')
    expect(resolved.value).toBe('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
  })

  it('resolves system to light and leaves no data-theme attribute', async () => {
    mockMatchMedia(false)
    const useTheme = await loadUseTheme()
    const { resolved } = useTheme()
    expect(resolved.value).toBe('light')
    expect(document.documentElement.hasAttribute('data-theme')).toBe(false)
  })

  it('honors a persisted explicit preference over the OS setting', async () => {
    localStorage.setItem('papermind_theme', 'dark')
    mockMatchMedia(false) // OS is light, but the explicit 'dark' wins
    const useTheme = await loadUseTheme()
    const { theme, resolved } = useTheme()
    expect(theme.value).toBe('dark')
    expect(resolved.value).toBe('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
  })

  it('setTheme persists to localStorage and applies the dataset', async () => {
    mockMatchMedia(false)
    const useTheme = await loadUseTheme()
    const { setTheme, theme, resolved } = useTheme()

    setTheme('dark')
    expect(theme.value).toBe('dark')
    expect(resolved.value).toBe('dark')
    expect(localStorage.getItem('papermind_theme')).toBe('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')

    setTheme('light')
    expect(resolved.value).toBe('light')
    expect(localStorage.getItem('papermind_theme')).toBe('light')
    expect(document.documentElement.hasAttribute('data-theme')).toBe(false)
  })

  it('reacts to OS theme changes while in system mode', async () => {
    const mql = mockMatchMedia(false)
    const useTheme = await loadUseTheme()
    const { resolved } = useTheme()
    expect(resolved.value).toBe('light')

    mql.dispatch(true) // OS flips to dark
    expect(resolved.value).toBe('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
  })
})
