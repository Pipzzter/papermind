import { describe, it, expect } from 'vitest'
import { RESERVED_USERNAMES, isValidUsername } from '../username'

// v3 (S2): the URL namespaces must be reserved so a handle can never shadow a
// route (/u/:username, /space/:owner/..., /join/:token). Mirrors the backend.
describe('reserved URL-namespace handles (v3 S2)', () => {
  it.each(['me', 'u', 'space', 'join'])('reserves "%s"', (h) => {
    expect(RESERVED_USERNAMES.has(h)).toBe(true)
    // "space"/"join" are format-valid but reserved -> not a usable handle.
    if (h.length >= 2) expect(isValidUsername(h)).toBe(false)
  })
})
