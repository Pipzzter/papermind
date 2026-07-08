import { describe, it, expect, vi, afterEach } from 'vitest'
import { mount } from '@vue/test-utils'
import GoogleSignInButton from '../GoogleSignInButton.vue'

const GIS_SRC = 'https://accounts.google.com/gsi/client'

afterEach(() => {
  vi.unstubAllEnvs()
  // Clean up any script the component may have injected.
  document.querySelectorAll(`script[src="${GIS_SRC}"]`).forEach((s) => s.remove())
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
