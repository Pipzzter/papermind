import { describe, it, expect } from 'vitest'
import { userInitial } from '../userInitial'

describe('userInitial', () => {
  it('returns "?" for null / undefined', () => {
    expect(userInitial(null)).toBe('?')
    expect(userInitial(undefined)).toBe('?')
  })

  it('prefers the full name and upper-cases the first letter', () => {
    expect(userInitial({ full_name: 'ada lovelace', email: 'a@x.io' })).toBe('A')
  })

  it('falls back to the email when there is no full name', () => {
    expect(userInitial({ full_name: null, email: 'grace@x.io' })).toBe('G')
    expect(userInitial({ full_name: '', email: 'grace@x.io' })).toBe('G')
  })

  it('ignores leading whitespace', () => {
    expect(userInitial({ full_name: '  bob', email: 'b@x.io' })).toBe('B')
  })

  it('returns "?" when neither name nor email is usable', () => {
    expect(userInitial({ full_name: '', email: '' })).toBe('?')
    expect(userInitial({ full_name: '   ', email: null })).toBe('?')
  })
})
