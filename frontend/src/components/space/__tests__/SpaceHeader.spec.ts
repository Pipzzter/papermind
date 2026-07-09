import { describe, it, expect } from 'vitest'
import { mount, RouterLinkStub } from '@vue/test-utils'
import SpaceHeader from '../SpaceHeader.vue'
import type { Subject } from '@/types'

function subjectObj(over: Partial<Subject> = {}): Subject {
  return {
    id: 7,
    name: 'Linear Algebra',
    slug: 'linear-algebra',
    description: null,
    created_at: '2026-03-01T00:00:00Z',
    document_count: 2,
    is_global: false,
    is_owner: true,
    member_count: 4,
    owner_username: 'ana',
    owner: { id: 1, username: 'ana', full_name: 'Ana Ng', avatar_url: null },
    is_subscribed: false,
    ...over,
  }
}

function mountHeader(subject: Subject) {
  return mount(SpaceHeader, {
    props: { subject, ownerHandle: 'ana', members: null },
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
}

function buttonTexts(w: ReturnType<typeof mountHeader>): string[] {
  return w.findAll('button').map((b) => b.text())
}

describe('SpaceHeader action visibility by role', () => {
  it('owner sees Upload, Invite and Settings (and no Subscribe)', () => {
    const w = mountHeader(subjectObj({ is_owner: true }))
    const texts = buttonTexts(w)
    expect(texts.some((t) => t.includes('Upload'))).toBe(true)
    expect(texts.some((t) => t.includes('Invite'))).toBe(true)
    expect(w.find('[aria-label="Space settings"]').exists()).toBe(true)
    expect(texts.some((t) => t.includes('Add to library'))).toBe(false)
    // Navigation actions are always present (RouterLinks).
    expect(w.text()).toContain('Open chat')
    expect(w.text()).toContain('Study')
  })

  it('member (non-owner, subscribed) sees Upload but not Invite/Settings/Subscribe', () => {
    const w = mountHeader(subjectObj({ is_owner: false, is_subscribed: true, is_global: false }))
    const texts = buttonTexts(w)
    expect(texts.some((t) => t.includes('Upload'))).toBe(true)
    expect(texts.some((t) => t.includes('Invite'))).toBe(false)
    expect(w.find('[aria-label="Space settings"]').exists()).toBe(false)
    expect(texts.some((t) => t.includes('Add to library'))).toBe(false)
  })

  it('community viewer (public, non-member) sees Add to library but not Upload/Invite', () => {
    const w = mountHeader(subjectObj({ is_owner: false, is_subscribed: false, is_global: true }))
    const texts = buttonTexts(w)
    expect(texts.some((t) => t.includes('Add to library'))).toBe(true)
    expect(texts.some((t) => t.includes('Upload'))).toBe(false)
    expect(texts.some((t) => t.includes('Invite'))).toBe(false)
  })

  it('renders the correct visibility badge', () => {
    expect(mountHeader(subjectObj({ is_global: false })).text()).toContain('Private')
    expect(mountHeader(subjectObj({ is_global: true })).text()).toContain('Public')
  })

  it('shows the member count', () => {
    expect(mountHeader(subjectObj({ member_count: 4 })).text()).toContain('4 members')
  })
})
