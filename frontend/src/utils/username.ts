/**
 * Username (URL handle) helpers — mirror the backend rules
 * (app/services/username.py) so the register form, the choose-username gate, and
 * the profile editor can live-normalize input and locally validate before the
 * server does. The server remains authoritative (409 taken / 422 invalid).
 */

export const USERNAME_MIN = 2
export const USERNAME_MAX = 30

/**
 * Reserved handles — kept in sync with backend RESERVED_USERNAMES.
 * `u`/`space`/`join` are v3 URL namespaces (`/u/:username`, `/space/:owner/...`,
 * `/join/:token`) so a handle can never shadow a route (DECISIONS D4, Session 2).
 */
export const RESERVED_USERNAMES: ReadonlySet<string> = new Set([
  'admin',
  'api',
  'login',
  'register',
  'profile',
  'library',
  'chat',
  'study',
  'settings',
  'me',
  'new',
  'u',
  'space',
  'join',
])

/** Human-facing format hint shown under the field. */
export const USERNAME_HINT =
  'lowercase letters, numbers and hyphens — no spaces, 2–30 characters'

// 2..30 lowercase alnum with internal hyphens; no leading/trailing hyphen.
const VALID_RE = /^[a-z0-9][a-z0-9-]{0,28}[a-z0-9]$/

/**
 * Live-normalize typed input toward the allowed charset: lowercase, drop any
 * character outside [a-z0-9-], and cap the length. Deliberately does NOT strip
 * edge hyphens (the user may still be typing) — final validity is decided by
 * {@link isValidUsername}.
 */
export function normalizeUsernameInput(raw: string): string {
  return raw
    .toLowerCase()
    .replace(/[^a-z0-9-]/g, '')
    .slice(0, USERNAME_MAX)
}

/** Full validity: normalized value matches the format AND is not reserved. */
export function isValidUsername(raw: string): boolean {
  const s = raw.trim().toLowerCase()
  return VALID_RE.test(s) && !RESERVED_USERNAMES.has(s)
}

/**
 * A specific, human-readable reason the candidate is invalid, or '' when it is
 * valid OR empty (an empty field shows the format hint, not an error). Used for
 * inline field feedback before submit.
 */
export function usernameError(raw: string): string {
  const s = raw.trim().toLowerCase()
  if (!s) return ''
  if (s.length < USERNAME_MIN) return `Use at least ${USERNAME_MIN} characters.`
  if (s.length > USERNAME_MAX) return `Use at most ${USERNAME_MAX} characters.`
  if (s.startsWith('-') || s.endsWith('-'))
    return 'Cannot start or end with a hyphen.'
  if (!/^[a-z0-9-]+$/.test(s))
    return 'Use lowercase letters, numbers and hyphens only.'
  if (RESERVED_USERNAMES.has(s)) return 'That username is reserved.'
  return ''
}
