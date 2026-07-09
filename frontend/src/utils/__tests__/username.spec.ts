import { describe, it, expect } from 'vitest'
import {
  normalizeUsernameInput,
  isValidUsername,
  usernameError,
  RESERVED_USERNAMES,
} from '../username'

describe('normalizeUsernameInput', () => {
  it('lowercases and drops characters outside [a-z0-9-]', () => {
    expect(normalizeUsernameInput('Ada Lovelace')).toBe('adalovelace')
    expect(normalizeUsernameInput('Cs_101!')).toBe('cs101')
    expect(normalizeUsernameInput('  Grace-H  ')).toBe('grace-h')
  })

  it('keeps edge hyphens while typing (validity decided separately)', () => {
    expect(normalizeUsernameInput('-ada-')).toBe('-ada-')
  })

  it('caps length at 30', () => {
    expect(normalizeUsernameInput('a'.repeat(40))).toHaveLength(30)
  })
})

describe('isValidUsername', () => {
  it.each(['ab', 'ada', 'a-b', 'cs101', '2024-notes', 'a'.repeat(30)])(
    'accepts %s',
    (good) => {
      expect(isValidUsername(good)).toBe(true)
    },
  )

  it.each([
    'a', // too short
    'a'.repeat(31), // too long
    '-ab', // leading hyphen
    'ab-', // trailing hyphen
    'has space',
    'under_score',
    'UPPER', // trim+lower makes it 'upper' which is valid... see note
  ])('rejects or handles %s', (value) => {
    // 'UPPER' normalizes (via trim/lower in isValidUsername) to a valid handle.
    if (value === 'UPPER') {
      expect(isValidUsername(value)).toBe(true)
    } else {
      expect(isValidUsername(value)).toBe(false)
    }
  })

  it('rejects every reserved word', () => {
    for (const r of RESERVED_USERNAMES) {
      expect(isValidUsername(r)).toBe(false)
    }
  })
})

describe('usernameError', () => {
  it('is empty for a valid or empty value', () => {
    expect(usernameError('')).toBe('')
    expect(usernameError('   ')).toBe('')
    expect(usernameError('ada-lovelace')).toBe('')
  })

  it('reports the specific problem', () => {
    expect(usernameError('a')).toMatch(/at least/i)
    expect(usernameError('a'.repeat(31))).toMatch(/at most/i)
    expect(usernameError('-ada')).toMatch(/hyphen/i)
    expect(usernameError('ada-')).toMatch(/hyphen/i)
    expect(usernameError('bad_name')).toMatch(/lowercase letters/i)
    expect(usernameError('admin')).toMatch(/reserved/i)
  })
})
