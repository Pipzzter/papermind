/**
 * Derive the single-letter avatar initial for a user.
 *
 * Prefers the full name, falls back to the email, and returns '?' when neither
 * is available (e.g. before the profile has loaded). Extracted so the header,
 * the settings page and any future avatar share ONE implementation (previously
 * duplicated in AppHeader.vue and the account page, now ProfileSettingsPage.vue).
 */
export interface HasNameEmail {
  full_name?: string | null
  email?: string | null
}

export function userInitial(user: HasNameEmail | null | undefined): string {
  if (!user) return '?'
  const source = user.full_name || user.email || ''
  const trimmed = source.trim()
  return trimmed ? trimmed.charAt(0).toUpperCase() : '?'
}
