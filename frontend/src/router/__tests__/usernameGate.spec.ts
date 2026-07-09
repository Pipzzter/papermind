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

  // --- v3 (S0): open routes (meta.open) — DECISIONS D7 / CONTRACTS C6 ---
  // Open routes (`/`, `/join/:token`) are non-public, so the gate still applies
  // to authed-without-handle users, but never to guests.
  it('gates an authed handle-less user on an open route (e.g. /join), preserving the redirect', () => {
    const r = usernameGateRedirect(
      ctx({ username: null, isPublic: false, routeName: 'join', fullPath: '/join/abc123' }),
    )
    expect(r).toEqual({ name: 'choose-username', query: { redirect: '/join/abc123' } })
  })

  it('does not gate a GUEST on an open route (open routes render for logged-out users)', () => {
    expect(
      usernameGateRedirect(
        ctx({ isAuthenticated: false, isPublic: false, routeName: 'home', fullPath: '/' }),
      ),
    ).toBeNull()
  })

  it('passes an authed user WITH a handle through an open route', () => {
    expect(
      usernameGateRedirect(ctx({ username: 'ada', isPublic: false, routeName: 'home' })),
    ).toBeNull()
  })

  // Public routes (login/register) keep today's behavior: the gate never fires
  // for them (the guard bounces an authed user to home instead). Guarding both
  // metas (open vs public) is what keeps `/` open while `/login` still bounces.
  it('never gates a public route even for a handle-less authed user', () => {
    expect(
      usernameGateRedirect(
        ctx({ username: null, isPublic: true, routeName: 'login', fullPath: '/login' }),
      ),
    ).toBeNull()
  })
})
