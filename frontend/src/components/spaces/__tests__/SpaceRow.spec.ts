import { describe, it, expect } from 'vitest'
import { mount, RouterLinkStub } from '@vue/test-utils'
import SpaceRow from '../SpaceRow.vue'
import type { Subject } from '@/types'

function space(over: Partial<Subject> = {}): Subject {
  return {
    id: 7,
    name: 'Linear Algebra',
    slug: 'linear-algebra',
    description: 'Vector spaces, eigenvalues and everything in between.',
    created_at: '2026-03-01T00:00:00Z',
    last_activity_at: '2026-03-05T00:00:00Z',
    joined_at: null,
    document_count: 3,
    is_global: true,
    is_owner: false,
    member_count: 12,
    owner_username: 'ana',
    owner: { id: 1, username: 'ana', full_name: 'Ana Ng', avatar_url: null },
    is_subscribed: false,
    members: [
      { id: 1, username: 'ana', full_name: 'Ana Ng', avatar_url: null },
      { id: 2, username: 'bo', full_name: null, avatar_url: null },
    ],
    relation: 'none',
    ...over,
  }
}

function mountRow(props: Partial<InstanceType<typeof SpaceRow>['$props']> = {}) {
  return mount(SpaceRow, {
    props: { space: space(), ...props },
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
}

describe('SpaceRow content', () => {
  it('renders the name, description and counts', () => {
    const text = mountRow().text()
    expect(text).toContain('Linear Algebra')
    expect(text).toContain('Vector spaces')
    expect(text).toContain('3 materials')
    expect(text).toContain('12 members')
    expect(text).toContain('@ana')
  })

  it('singularises the counts', () => {
    const text = mountRow({ space: space({ document_count: 1, member_count: 1 }) }).text()
    expect(text).toContain('1 material')
    expect(text).not.toContain('1 materials')
    expect(text).toContain('1 member')
  })

  it('links the name to the owner-scoped space route', () => {
    const link = mountRow().findComponent(RouterLinkStub)
    expect(link.props('to')).toEqual({
      name: 'space',
      params: { owner: 'ana', subjectSlug: 'linear-algebra' },
    })
  })

  it('renders plain text instead of a dead link when the owner has no handle', () => {
    const w = mountRow({ space: space({ owner_username: null }) })
    expect(w.findComponent(RouterLinkStub).exists()).toBe(false)
    expect(w.text()).toContain('Linear Algebra')
  })

  it('shows the visibility badge', () => {
    expect(mountRow({ space: space({ is_global: true }) }).text()).toContain('Public')
    expect(mountRow({ space: space({ is_global: false }) }).text()).toContain('Private')
  })
})

describe('SpaceRow discover variant', () => {
  it('offers Join to a stranger and emits `join` with the space on click', async () => {
    const w = mountRow({ variant: 'discover' })
    const join = w.findAll('button').find((b) => b.text().includes('Join'))
    expect(join).toBeTruthy()
    await join!.trigger('click')
    expect(w.emitted('join')).toHaveLength(1)
    expect(w.emitted('join')![0][0]).toMatchObject({ id: 7 })
  })

  it('hides Join for a space the caller owns', () => {
    const w = mountRow({ variant: 'discover', space: space({ relation: 'owner', is_owner: true }) })
    expect(w.findAll('button').some((b) => b.text().includes('Join'))).toBe(false)
  })

  it('offers Leave (as "Joined") for a space the caller is already a member of', async () => {
    const w = mountRow({ variant: 'discover', space: space({ relation: 'member' }) })
    const btn = w.findAll('button').find((b) => b.text().includes('Joined'))
    expect(btn).toBeTruthy()
    await btn!.trigger('click')
    expect(w.emitted('leave')).toHaveLength(1)
  })

  it('disables the Join control while busy', () => {
    const w = mountRow({ variant: 'discover', busy: true })
    const join = w.findAll('button').find((b) => b.text().includes('Join'))!
    expect(join.attributes('disabled')).toBeDefined()
  })
})

describe('SpaceRow mine variant', () => {
  it('renders the #actions slot and no Join button', () => {
    const w = mount(SpaceRow, {
      props: { space: space({ relation: 'owner', is_owner: true }) },
      slots: { actions: '<button class="act">Open</button>' },
      global: { stubs: { RouterLink: RouterLinkStub } },
    })
    expect(w.find('button.act').exists()).toBe(true)
    expect(w.findAll('button').some((b) => b.text() === 'Join')).toBe(false)
    expect(w.text()).toContain('Owner')
  })

  it('emits `open` when the name link is activated', async () => {
    const w = mountRow()
    await w.findComponent(RouterLinkStub).trigger('click')
    expect(w.emitted('open')).toHaveLength(1)
  })
})
