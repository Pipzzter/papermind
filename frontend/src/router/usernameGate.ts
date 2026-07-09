/**
 * Pure decision for the "choose your username" gate, factored out of the router
 * guard so it can be unit-tested without a router instance.
 *
 * An authenticated user whose profile has loaded but who has no `username` is
 * redirected to the choose-username page before using any non-public route
 * (Google/legacy users pick their handle here). Conversely, a user who already
 * has a handle is bounced off the choose-username page. Anything else passes
 * through (return null).
 *
 * The guard only acts once `auth.user` has loaded (`userLoaded`); before that we
 * let navigation proceed and re-check on the next navigation (bootstrap races).
 *
 * `meta.open` routes (`/`, `/join/:token`) are NOT public, so this gate still
 * fires for an authed-but-handle-less user on them (they pick a handle, then
 * return via the preserved `?redirect`). Guests are never gated (the first check
 * requires `isAuthenticated`), so open routes still render for logged-out users.
 */
export interface GateContext {
  isAuthenticated: boolean
  /** True once auth.user has been fetched (null user => not yet loaded). */
  userLoaded: boolean
  /** The loaded user's handle (null/empty => must pick one). */
  username: string | null | undefined
  /** Whether the target route is public (login/register/etc.). */
  isPublic: boolean
  /** Target route name. */
  routeName: string | null | undefined
  /** Target fullPath, preserved as ?redirect so we return here after picking. */
  fullPath: string
}

export type GateRedirect =
  | { name: 'choose-username'; query: { redirect: string } }
  | { name: 'home' }
  | null

export function usernameGateRedirect(ctx: GateContext): GateRedirect {
  // Only gate authenticated users whose profile has actually loaded.
  if (!ctx.isAuthenticated || !ctx.userLoaded) return null

  const onChoose = ctx.routeName === 'choose-username'
  const needsHandle = !ctx.username

  // No handle yet: force the picker for any non-public route (except the picker
  // itself and the themed 404, which render for everyone).
  if (
    needsHandle &&
    !ctx.isPublic &&
    !onChoose &&
    ctx.routeName !== 'not-found'
  ) {
    return { name: 'choose-username', query: { redirect: ctx.fullPath } }
  }

  // Already has a handle but sitting on the picker: send them home.
  if (!needsHandle && onChoose) {
    return { name: 'home' }
  }

  return null
}
