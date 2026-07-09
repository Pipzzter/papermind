import { describe, it, expect, beforeEach } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { useAuthStore } from '@/stores/auth'
import HomePage from '../HomePage.vue'

// Stub the two branch views so the test asserts the SWITCH, not their internals.
const stubs = {
  LandingView: { template: '<div class="stub-landing" />' },
  DashboardPlaceholder: { template: '<div class="stub-dashboard" />' },
}

beforeEach(() => {
  localStorage.clear()
  setActivePinia(createPinia())
})

describe('HomePage switcher (DECISIONS D7)', () => {
  it('renders the guest LandingView when unauthenticated', () => {
    const wrapper = mount(HomePage, { global: { stubs } })
    expect(wrapper.find('.stub-landing').exists()).toBe(true)
    expect(wrapper.find('.stub-dashboard').exists()).toBe(false)
  })

  it('renders the DashboardPlaceholder (authed branch Session 5 replaces) when authenticated', () => {
    // A token is all `isAuthenticated` needs.
    useAuthStore().token = 'header.payload.signature'
    const wrapper = mount(HomePage, { global: { stubs } })
    expect(wrapper.find('.stub-dashboard').exists()).toBe(true)
    expect(wrapper.find('.stub-landing').exists()).toBe(false)
  })
})
