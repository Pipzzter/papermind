import { describe, it, expect, beforeEach, vi } from 'vitest'

/**
 * useTheme is a module-level singleton, so each test resets the module registry
 * and re-imports it fresh (after installing a matchMedia mock + localStorage
 * state) to get independent state.
 *
 * v4: the preference is 'light' | 'dark' only. `prefers-color-scheme` is read
 * ONCE (to seed a first-run user or migrate a legacy 'system' value) and never
 * listened to.
 */

interface MockMql {
  matches: boolean
  media: string
  addEventListener: ReturnType<typeof vi.fn>
  removeEventListener: ReturnType<typeof vi.fn>
  addListener: ReturnType<typeof vi.fn>
  removeListener: ReturnType<typeof vi.fn>
}

function mockMatchMedia(matches: boolean): { mql: MockMql; calls: () => number } {
  const mql: MockMql = {
    matches,
    media: '(prefers-color-scheme: dark)',
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
  }
  const spy = vi.fn().mockReturnValue(mql)
  window.matchMedia = spy as unknown as typeof window.matchMedia
  return { mql, calls: () => spy.mock.calls.length }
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
  it('seeds from prefers-color-scheme when nothing is stored (dark OS)', async () => {
    mockMatchMedia(true)
    const useTheme = await loadUseTheme()
    const { theme, resolved } = useTheme()
    expect(theme.value).toBe('dark')
    expect(resolved.value).toBe('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
    // The seed is persisted, so the OS is never consulted again.
    expect(localStorage.getItem('papermind_theme')).toBe('dark')
  })

  it('seeds to light on a light OS and leaves no data-theme attribute', async () => {
    mockMatchMedia(false)
    const useTheme = await loadUseTheme()
    const { theme, resolved } = useTheme()
    expect(theme.value).toBe('light')
    expect(resolved.value).toBe('light')
    expect(document.documentElement.hasAttribute('data-theme')).toBe(false)
    expect(localStorage.getItem('papermind_theme')).toBe('light')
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

  it("migrates a legacy stored 'system' to dark when the OS prefers dark", async () => {
    localStorage.setItem('papermind_theme', 'system')
    mockMatchMedia(true)
    const useTheme = await loadUseTheme()
    const { theme } = useTheme()
    expect(theme.value).toBe('dark')
    expect(localStorage.getItem('papermind_theme')).toBe('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
  })

  it("migrates a legacy stored 'system' to light when the OS prefers light", async () => {
    localStorage.setItem('papermind_theme', 'system')
    mockMatchMedia(false)
    const useTheme = await loadUseTheme()
    const { theme } = useTheme()
    expect(theme.value).toBe('light')
    expect(localStorage.getItem('papermind_theme')).toBe('light')
    expect(document.documentElement.hasAttribute('data-theme')).toBe(false)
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

  it('never subscribes to OS theme changes', async () => {
    const { mql } = mockMatchMedia(false)
    const useTheme = await loadUseTheme()
    useTheme().setTheme('dark')
    expect(mql.addEventListener).not.toHaveBeenCalled()
    expect(mql.addListener).not.toHaveBeenCalled()
  })

  it('does not re-read the media query once a preference is stored', async () => {
    localStorage.setItem('papermind_theme', 'light')
    const { calls } = mockMatchMedia(true)
    const useTheme = await loadUseTheme()
    const { setTheme } = useTheme()
    setTheme('dark')
    setTheme('light')
    expect(calls()).toBe(0)
  })
})
