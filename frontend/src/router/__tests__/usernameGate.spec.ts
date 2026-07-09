import { describe, it, expect } from 'vitest'
import { usernameGateRedirect, type GateContext } from '../usernameGate'

function ctx(overrides: Partial<GateContext> = {}): GateContext {
  return {
    isAuthenticated: true,
    userLoaded: true,
    username: null,
    isPublic: false,
    routeName: 'home',
    fullPath: '/',
    ...overrides,
  }
}

describe('usernameGateRedirect', () => {
  it('passes through when not authenticated', () => {
    expect(usernameGateRedirect(ctx({ isAuthenticated: false }))).toBeNull()
  })

  it('passes through until the profile has loaded (bootstrap race)', () => {
    expect(usernameGateRedirect(ctx({ userLoaded: false }))).toBeNull()
  })

  it('redirects a handle-less user to choose-username, preserving the target', () => {
    const r = usernameGateRedirect(ctx({ username: null, fullPath: '/library' }))
    expect(r).toEqual({ name: 'choose-username', query: { redirect: '/library' } })
  })

  it('treats an empty-string username as "needs a handle"', () => {
    const r = usernameGateRedirect(ctx({ username: '', fullPath: '/chat' }))
    expect(r).toEqual({ name: 'choose-username', query: { redirect: '/chat' } })
  })

  it('does not gate public routes', () => {
    expect(usernameGateRedirect(ctx({ username: null, isPublic: true, routeName: 'login' }))).toBeNull()
  })

  it('does not gate the choose-username route itself (no loop)', () => {
    expect(usernameGateRedirect(ctx({ username: null, routeName: 'choose-username' }))).toBeNull()
  })

  it('does not gate the themed 404', () => {
    expect(usernameGateRedirect(ctx({ username: null, routeName: 'not-found' }))).toBeNull()
  })

  it('bounces a user who already has a handle off the choose page', () => {
    const r = usernameGateRedirect(ctx({ username: 'ada', routeName: 'choose-username' }))
    expect(r).toEqual({ name: 'home' })
  })

  it('passes through a user with a handle on a normal route', () => {
    expect(usernameGateRedirect(ctx({ username: 'ada', routeName: 'home' }))).toBeNull()
  })
})
