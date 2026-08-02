import { describe, it, expect, vi, afterEach } from 'vitest'
import { nextTick } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import GoogleSignInButton, { gisThemeForResolved } from '../GoogleSignInButton.vue'
import { useTheme } from '@/composables/useTheme'

const GIS_SRC = 'https://accounts.google.com/gsi/client'

type GisWindow = Window & { google?: unknown }

afterEach(() => {
  vi.unstubAllEnvs()
  // Clean up any script the component may have injected.
  document.querySelectorAll(`script[src="${GIS_SRC}"]`).forEach((s) => s.remove())
  // Reset the mocked GIS API + theme singleton so tests stay independent.
  delete (window as GisWindow).google
  // v4 (ORCHESTRATOR C6): the theme is 'light' | 'dark' only — 'light' resets it.
  useTheme().setTheme('light')
})

describe('GoogleSignInButton (feature flag)', () => {
  it('renders nothing and loads no script when VITE_GOOGLE_CLIENT_ID is empty', () => {
    vi.stubEnv('VITE_GOOGLE_CLIENT_ID', '')
    const wrapper = mount(GoogleSignInButton)

    // Flag off => the app must work with zero Google configuration.
    expect(wrapper.find('div').exists()).toBe(false)
    // And the external GIS script is never injected.
    expect(document.querySelector(`script[src="${GIS_SRC}"]`)).toBeNull()
  })

  it('renders the button container when a client id is configured', () => {
    vi.stubEnv('VITE_GOOGLE_CLIENT_ID', 'test-google-client-id')
    const wrapper = mount(GoogleSignInButton)

    // The mount point for Google's rendered button is present.
    expect(wrapper.find('div').exists()).toBe(true)
  })
})

describe('gisThemeForResolved (DESIGN §12 theme mapping)', () => {
  it('maps dark -> filled_black and light -> outline', () => {
    expect(gisThemeForResolved('dark')).toBe('filled_black')
    expect(gisThemeForResolved('light')).toBe('outline')
  })
})

describe('GoogleSignInButton (theme-aware rendering)', () => {
  /**
   * Stub just the slice of GIS we use so onMounted resolves immediately (no
   * script injection) and we can inspect the options passed to renderButton.
   */
  function stubGis() {
    const initialize = vi.fn()
    const renderButton = vi.fn()
    ;(window as GisWindow).google = { accounts: { id: { initialize, renderButton } } }
    return { initialize, renderButton }
  }

  it('renders the theme-mapped variant and re-renders when the theme flips', async () => {
    vi.stubEnv('VITE_GOOGLE_CLIENT_ID', 'test-google-client-id')
    useTheme().setTheme('light')
    const { renderButton } = stubGis()

    mount(GoogleSignInButton, { attachTo: document.body })
    await flushPromises()

    // Light theme -> the "outline" pill.
    expect(renderButton).toHaveBeenCalledTimes(1)
    expect(renderButton.mock.calls[0]![1]).toMatchObject({ theme: 'outline' })

    // Flip to dark: the button must re-render as "filled_black".
    useTheme().setTheme('dark')
    await nextTick()
    await flushPromises()

    expect(renderButton).toHaveBeenCalledTimes(2)
    expect(renderButton.mock.calls[1]![1]).toMatchObject({ theme: 'filled_black' })
  })
})
