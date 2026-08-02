import { describe, it, expect } from 'vitest'
import { mount, RouterLinkStub } from '@vue/test-utils'
import ProfileIdentityCard from '../ProfileIdentityCard.vue'
import type { User } from '@/types'

function makeUser(overrides: Partial<User> = {}): User {
  return {
    id: 1,
    email: 'ada@example.com',
    full_name: 'Ada Lovelace',
    username: 'ada',
    avatar_url: null,
    bio: 'Writing the first program.',
    github_url: 'https://github.com/ada',
    has_gemini_key: false,
    has_openai_key: false,
    ai_provider: null,
    available_providers: [],
    is_admin: false,
    ...overrides,
  }
}

function mountCard(user: User | null) {
  return mount(ProfileIdentityCard, {
    props: { user },
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
}

describe('ProfileIdentityCard (plan 04 §2a)', () => {
  it('greets by first name and shows name, handle, bio and GitHub', () => {
    const w = mountCard(makeUser())

    expect(w.find('h1').text()).toMatch(/^Good (morning|afternoon|evening|night), Ada$/)
    expect(w.text()).toContain('Ada Lovelace')
    expect(w.text()).toContain('@ada')
    expect(w.text()).toContain('Writing the first program.')
    expect(w.text()).toContain('github.com/ada')
  })

  it('links Profile settings to /settings and the public profile to /u/:username', () => {
    const w = mountCard(makeUser())
    const targets = w.findAllComponents(RouterLinkStub).map((l) => l.props('to'))

    expect(targets).toContainEqual({ name: 'settings' })
    expect(targets).toContainEqual({ name: 'user-profile', params: { username: 'ada' } })
  })

  it('labels the public-profile door "View as public" (v5, reports #2/#6)', () => {
    // One phrase across all three doors into /u/:me — here, UserMenu and
    // Settings — so it reads as a preview, not as "my account".
    const w = mountCard(makeUser())
    expect(w.text()).toContain('View as public')
    expect(w.text()).not.toContain('View public profile')
  })

  it('hides the public-profile link and offers a username prompt when there is no handle', () => {
    const w = mountCard(makeUser({ username: null, full_name: 'Ada Lovelace' }))
    const targets = w.findAllComponents(RouterLinkStub).map((l) => l.props('to'))

    expect(targets.some((t) => typeof t === 'object' && t?.name === 'user-profile')).toBe(false)
    expect(w.text()).toContain('Pick a username')
  })

  it('emits new-space from the New space button', async () => {
    const w = mountCard(makeUser())
    await w.find('button.btn-primary').trigger('click')
    expect(w.emitted('new-space')).toHaveLength(1)
  })

  it('renders a skeleton (not a crash) when the session user is unavailable', () => {
    const w = mountCard(null)
    expect(w.find('[aria-busy="true"]').exists()).toBe(true)
    expect(w.findAll('.skeleton').length).toBeGreaterThan(0)
    expect(w.find('h1').exists()).toBe(false)
  })
})
