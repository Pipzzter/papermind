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
    last_activity_at: '2026-03-02T00:00:00Z',
    joined_at: null,
    document_count: 2,
    is_global: false,
    is_owner: true,
    member_count: 4,
    owner_username: 'ana',
    owner: { id: 1, username: 'ana', full_name: 'Ana Ng', avatar_url: null },
    is_subscribed: false,
    members: [{ id: 1, username: 'ana', full_name: 'Ana Ng', avatar_url: null }],
    relation: 'owner',
    ...over,
  }
}

function mountHeader(subject: Subject) {
  return mount(SpaceHeader, {
    props: { subject, ownerHandle: 'ana' },
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
}

function buttonTexts(w: ReturnType<typeof mountHeader>): string[] {
  return w.findAll('button').map((b) => b.text())
}

/**
 * The three role-dependent action sets (fixes-v5 #7):
 *   owner          Chat · Upload · Invite · ⚙ Settings
 *   member         Chat · Upload · Leave space
 *   public browser Chat · Add to library
 */
describe('SpaceHeader action visibility by role', () => {
  it('owner sees Upload, Invite and Settings (and no Subscribe, no Leave)', () => {
    const w = mountHeader(subjectObj({ is_owner: true }))
    const texts = buttonTexts(w)
    expect(texts.some((t) => t.includes('Upload'))).toBe(true)
    expect(texts.some((t) => t.includes('Invite'))).toBe(true)
    expect(w.find('[aria-label="Space settings"]').exists()).toBe(true)
    expect(texts.some((t) => t.includes('Add to library'))).toBe(false)
    // The owner cannot leave their own space (the backend 400s) — they delete it
    // from the settings danger zone instead.
    expect(w.find('[data-testid="leave-space"]').exists()).toBe(false)
    // Chat is a RouterLink and always present.
    expect(w.text()).toContain('Chat')
  })

  it('member (non-owner, subscribed) sees Upload and Leave, not Invite/Settings/Subscribe', () => {
    const w = mountHeader(
      subjectObj({ is_owner: false, is_subscribed: true, is_global: false, relation: 'member' }),
    )
    const texts = buttonTexts(w)
    expect(texts.some((t) => t.includes('Upload'))).toBe(true)
    expect(texts.some((t) => t.includes('Invite'))).toBe(false)
    expect(w.find('[aria-label="Space settings"]').exists()).toBe(false)
    expect(texts.some((t) => t.includes('Add to library'))).toBe(false)
    // Leave is a plain labelled button, not an overflow-menu item.
    expect(w.find('[data-testid="leave-space"]').exists()).toBe(true)
    expect(texts.some((t) => t.includes('Leave space'))).toBe(true)
  })

  it('emits leave when the member clicks it', async () => {
    const w = mountHeader(subjectObj({ is_owner: false, is_subscribed: true, relation: 'member' }))
    await w.get('[data-testid="leave-space"]').trigger('click')
    expect(w.emitted('leave')).toHaveLength(1)
  })

  it('community viewer (public, non-member) sees Add to library but not Upload/Invite/Leave', () => {
    const w = mountHeader(
      subjectObj({ is_owner: false, is_subscribed: false, is_global: true, relation: 'none' }),
    )
    const texts = buttonTexts(w)
    expect(texts.some((t) => t.includes('Add to library'))).toBe(true)
    expect(texts.some((t) => t.includes('Upload'))).toBe(false)
    expect(texts.some((t) => t.includes('Invite'))).toBe(false)
    // Nothing to leave — they never joined.
    expect(w.find('[data-testid="leave-space"]').exists()).toBe(false)
  })

  it('the Study button is gone — Learn is a tab now', () => {
    expect(mountHeader(subjectObj()).text()).not.toContain('Study')
  })

  it('renders the shared SpaceBadges pills (visibility + relation)', () => {
    expect(mountHeader(subjectObj({ is_global: false })).text()).toContain('Private')
    const pub = mountHeader(subjectObj({ is_global: true, relation: 'member' }))
    expect(pub.text()).toContain('Public')
    expect(pub.text()).toContain('Member')
  })

  it('shows the owner handle and the material/member counts', () => {
    const w = mountHeader(subjectObj({ member_count: 4, document_count: 2 }))
    expect(w.text()).toContain('@ana')
    expect(w.text()).toContain('2 materials')
    expect(w.text()).toContain('4 members')
  })
})
