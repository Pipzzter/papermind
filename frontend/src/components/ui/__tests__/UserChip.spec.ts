import { describe, it, expect } from 'vitest'
import { mount, RouterLinkStub } from '@vue/test-utils'
import UserChip from '../UserChip.vue'

function mountChip(props: Record<string, unknown>) {
  return mount(UserChip, {
    props,
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
}

describe('UserChip', () => {
  it('links to /u/:username when a username is present and link is not disabled', () => {
    const w = mountChip({
      user: { id: 1, username: 'ada', full_name: 'Ada Lovelace', avatar_url: null },
    })
    const link = w.findComponent(RouterLinkStub)
    expect(link.exists()).toBe(true)
    expect(link.props('to')).toBe('/u/ada')
    expect(w.text()).toContain('Ada Lovelace')
  })

  it('renders plain (no link) when link=false', () => {
    const w = mountChip({
      user: { id: 1, username: 'ada', full_name: 'Ada', avatar_url: null },
      link: false,
    })
    expect(w.findComponent(RouterLinkStub).exists()).toBe(false)
    expect(w.element.tagName).toBe('SPAN')
  })

  it('renders plain when there is no username to link to (guards link)', () => {
    const w = mountChip({
      user: { id: 2, username: null, full_name: 'No Handle', avatar_url: null },
    })
    expect(w.findComponent(RouterLinkStub).exists()).toBe(false)
    expect(w.text()).toContain('No Handle')
  })

  it('falls back full_name -> @username -> Unknown', () => {
    expect(
      mountChip({ user: { id: 3, username: 'grace', full_name: null, avatar_url: null }, link: false }).text(),
    ).toContain('@grace')
    expect(
      mountChip({ user: { id: 4, username: null, full_name: null, avatar_url: null } }).text(),
    ).toContain('Unknown')
  })

  it('derives the initial from full_name, else username, else "?"', () => {
    expect(
      mountChip({ user: { id: 5, username: 'x', full_name: 'Zoe', avatar_url: null }, link: false })
        .find('[role="img"]')
        .text(),
    ).toBe('Z')
    expect(
      mountChip({ user: { id: 6, username: 'yara', full_name: null, avatar_url: null }, link: false })
        .find('[role="img"]')
        .text(),
    ).toBe('Y')
    expect(mountChip({ user: null }).find('[role="img"]').text()).toBe('?')
  })

  it('renders an <img> when avatar_url is present', () => {
    const w = mountChip({
      user: { id: 7, username: 'ada', full_name: 'Ada', avatar_url: 'https://cdn/x.png' },
      link: false,
    })
    expect(w.find('img').exists()).toBe(true)
    expect(w.find('img').attributes('src')).toBe('https://cdn/x.png')
  })

  it('shows an optional subtitle', () => {
    const w = mountChip({
      user: { id: 8, username: 'ada', full_name: 'Ada', avatar_url: null },
      subtitle: 'Owner',
      link: false,
    })
    expect(w.text()).toContain('Owner')
  })
})
