import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import MemberStack from '../MemberStack.vue'
import type { UserRef } from '@/types'

function refs(n: number): UserRef[] {
  return Array.from({ length: n }, (_, i) => ({
    id: i + 1,
    username: `u${i + 1}`,
    full_name: i === 0 ? 'Ana Ng' : null,
    avatar_url: null,
  }))
}

describe('MemberStack', () => {
  it('caps the rendered avatars at `max` (default 4)', () => {
    const w = mount(MemberStack, { props: { members: refs(7), total: 7 } })
    // 4 avatars + one "+N" disc
    expect(w.findAll('[title]')).toHaveLength(5)
    expect(w.text()).toContain('+3')
  })

  it('renders no overflow disc when everyone fits', () => {
    const w = mount(MemberStack, { props: { members: refs(3), total: 3 } })
    expect(w.text()).not.toContain('+')
  })

  it('counts overflow from `total`, not from the preview length', () => {
    // The API only previews 5 members but the space has 40 people in it.
    const w = mount(MemberStack, { props: { members: refs(5), total: 40, max: 4 } })
    expect(w.text()).toContain('+36')
  })

  it('falls back to the preview length when `total` is omitted', () => {
    const w = mount(MemberStack, { props: { members: refs(2) } })
    expect(w.attributes('aria-label')).toBe('2 members')
  })

  it('labels the whole stack once and hides the individual discs', () => {
    const w = mount(MemberStack, { props: { members: refs(2), total: 1 } })
    expect(w.attributes('aria-label')).toBe('1 member')
    expect(w.findAll('[aria-hidden="true"]').length).toBeGreaterThan(0)
  })

  it('titles each avatar with the full name or @username', () => {
    const w = mount(MemberStack, { props: { members: refs(2), total: 2 } })
    const titles = w.findAll('[title]').map((n) => n.attributes('title'))
    expect(titles).toEqual(['Ana Ng', '@u2'])
  })

  it('renders nothing at all for an empty stack', () => {
    const w = mount(MemberStack, { props: { members: [], total: 0 } })
    expect(w.find('div').exists()).toBe(false)
  })
})
