import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises, RouterLinkStub } from '@vue/test-utils'
import { setActivePinia, createPinia, type Pinia } from 'pinia'
import { useAuthStore } from '@/stores/auth'
import UserProfilePage from '../UserProfilePage.vue'
import BackButton from '@/components/ui/BackButton.vue'
import { usersApi } from '@/api/services'
import { ApiError } from '@/api/client'
import type { PublicProfile, User } from '@/types'

// Stub the API layer so nothing hits the network.
vi.mock('@/api/services', () => ({
  usersApi: { getPublicProfile: vi.fn() },
}))

// The page reads route.params.username via useRoute; drive it with a mutable
// handle. `useRouter` is stubbed too — BackButton (mounted for real, since its
// presence IS the fix for reports #2/#6) pops history through it.
let mockHandle = 'ada'
const routerBack = vi.fn()
const routerReplace = vi.fn()
vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRoute: () => ({ params: { username: mockHandle } }),
    useRouter: () => ({ back: routerBack, replace: routerReplace }),
  }
})

/** vue-router writes `{ back: <path> }` into history.state when IT pushed the entry. */
function setHistoryState(state: unknown) {
  Object.defineProperty(window.history, 'state', { value: state, configurable: true })
}

function profileFixture(over: Partial<PublicProfile> = {}): PublicProfile {
  return {
    username: 'ada',
    full_name: 'Ada Lovelace',
    avatar_url: null,
    bio: 'Enchantress of numbers.',
    github_url: 'https://github.com/ada-l',
    created_at: '2026-03-01T00:00:00Z',
    stats: { public_spaces: 2, shared_documents: 5 },
    spaces: [],
    ...over,
  }
}

let pinia: Pinia

/** v4: "Edit profile" points at the named `settings` route, not the old /profile path. */
function isSettingsTarget(to: unknown): boolean {
  return typeof to === 'object' && to !== null && (to as { name?: string }).name === 'settings'
}

function mountPage() {
  return mount(UserProfilePage, {
    global: {
      plugins: [pinia],
      stubs: {
        RouterLink: RouterLinkStub,
        UserAvatar: true,
        BrandMark: true,
        PublicSpaceCard: true,
        AppIcon: true,
      },
    },
  })
}

function setAuthUser(user: Partial<User> | null) {
  const auth = useAuthStore()
  auth.user = user as User | null
}

/** `{ name: 'home' }` — the self-banner's "Back to my home" target. */
function isHomeTarget(to: unknown): boolean {
  return typeof to === 'object' && to !== null && (to as { name?: string }).name === 'home'
}

beforeEach(() => {
  pinia = createPinia()
  setActivePinia(pinia)
  mockHandle = 'ada'
  vi.mocked(usersApi.getPublicProfile).mockReset()
  routerBack.mockReset()
  routerReplace.mockReset()
  setHistoryState(null)
})

describe('UserProfilePage', () => {
  it('renders the identity card (name, @handle, bio)', async () => {
    vi.mocked(usersApi.getPublicProfile).mockResolvedValue(profileFixture())
    setAuthUser({ username: 'someone-else' })
    const w = mountPage()
    await flushPromises()

    expect(usersApi.getPublicProfile).toHaveBeenCalledWith('ada')
    expect(w.text()).toContain('Ada Lovelace')
    expect(w.text()).toContain('@ada')
    expect(w.text()).toContain('Enchantress of numbers.')
    // Stats surfaced.
    expect(w.text()).toContain('2')
    expect(w.text()).toContain('5')
  })

  it('renders the GitHub link with safe rel + target and the parsed handle', async () => {
    vi.mocked(usersApi.getPublicProfile).mockResolvedValue(profileFixture())
    setAuthUser(null)
    const w = mountPage()
    await flushPromises()

    const link = w.find('a[href="https://github.com/ada-l"]')
    expect(link.exists()).toBe(true)
    expect(link.attributes('target')).toBe('_blank')
    expect(link.attributes('rel')).toBe('noopener noreferrer nofollow')
    expect(link.text()).toContain('ada-l')
  })

  it('shows "Edit profile" only when viewing yourself (→ the settings route)', async () => {
    vi.mocked(usersApi.getPublicProfile).mockResolvedValue(profileFixture({ username: 'ada' }))
    setAuthUser({ username: 'ada' })
    const w = mountPage()
    await flushPromises()

    const editLinks = w
      .findAllComponents(RouterLinkStub)
      .filter((l) => isSettingsTarget(l.props('to')))
    expect(editLinks.length).toBe(1)
    expect(w.text()).toContain('Edit profile')
  })

  it('does not show "Edit profile" for another user', async () => {
    vi.mocked(usersApi.getPublicProfile).mockResolvedValue(profileFixture({ username: 'ada' }))
    setAuthUser({ username: 'bob' })
    const w = mountPage()
    await flushPromises()

    const editLinks = w
      .findAllComponents(RouterLinkStub)
      .filter((l) => isSettingsTarget(l.props('to')))
    expect(editLinks.length).toBe(0)
    expect(w.text()).not.toContain('Edit profile')
  })

  it('renders a themed 404 for an unknown handle', async () => {
    vi.mocked(usersApi.getPublicProfile).mockRejectedValue(new ApiError('Not found', 404))
    mockHandle = 'ghost'
    setAuthUser(null)
    const w = mountPage()
    await flushPromises()

    expect(w.text()).toContain('Profile not found')
    expect(w.text()).toContain('@ghost')
  })

  it('renders the empty state when there are no public spaces', async () => {
    vi.mocked(usersApi.getPublicProfile).mockResolvedValue(
      profileFixture({ spaces: [], stats: { public_spaces: 0, shared_documents: 0 } }),
    )
    setAuthUser(null)
    const w = mountPage()
    await flushPromises()
    expect(w.text()).toContain('No public spaces yet')
  })
})

/**
 * Reports #2 + #6: `/u/:username` was a one-way door. The BackButton must exist
 * on EVERY branch — landing on the error card with no escape is the worst case,
 * not an edge case.
 */
describe('UserProfilePage — back affordance (reports #2, #6)', () => {
  it('renders a BackButton on the loaded profile', async () => {
    vi.mocked(usersApi.getPublicProfile).mockResolvedValue(profileFixture())
    setAuthUser({ username: 'bob' })
    const w = mountPage()
    await flushPromises()

    expect(w.findComponent(BackButton).exists()).toBe(true)
    expect(w.text()).toContain('Ada Lovelace')
  })

  it('renders a BackButton on the not-found card', async () => {
    vi.mocked(usersApi.getPublicProfile).mockRejectedValue(new ApiError('Not found', 404))
    mockHandle = 'ghost'
    setAuthUser(null)
    const w = mountPage()
    await flushPromises()

    expect(w.text()).toContain('Profile not found')
    expect(w.findComponent(BackButton).exists()).toBe(true)
  })

  it('renders a BackButton on the load-error card', async () => {
    vi.mocked(usersApi.getPublicProfile).mockRejectedValue(new Error('network down'))
    setAuthUser(null)
    const w = mountPage()
    await flushPromises()

    expect(w.text()).toContain("Couldn't load this profile")
    expect(w.findComponent(BackButton).exists()).toBe(true)
  })

  it('pops history when the app owns the previous entry (/ -> /u/me -> back)', async () => {
    setHistoryState({ back: '/', current: '/u/ada' })
    vi.mocked(usersApi.getPublicProfile).mockResolvedValue(profileFixture())
    setAuthUser({ username: 'ada' })
    const w = mountPage()
    await flushPromises()

    await w.findComponent(BackButton).find('button').trigger('click')
    expect(routerBack).toHaveBeenCalledTimes(1)
    expect(routerReplace).not.toHaveBeenCalled()
  })

  it('replaces with home on a cold load, rather than leaving the app', async () => {
    setHistoryState({ back: null, current: '/u/ada' })
    vi.mocked(usersApi.getPublicProfile).mockResolvedValue(profileFixture())
    setAuthUser(null)
    const w = mountPage()
    await flushPromises()

    await w.findComponent(BackButton).find('button').trigger('click')
    expect(routerBack).not.toHaveBeenCalled()
    expect(routerReplace).toHaveBeenCalledWith({ name: 'home' })
  })
})

describe('UserProfilePage — self-view banner (report #6)', () => {
  it('explains the page and offers both doors back when viewing yourself', async () => {
    vi.mocked(usersApi.getPublicProfile).mockResolvedValue(profileFixture({ username: 'ada' }))
    setAuthUser({ username: 'ada' })
    const w = mountPage()
    await flushPromises()

    const banner = w.find('[data-test="self-profile-banner"]')
    expect(banner.exists()).toBe(true)
    expect(banner.text()).toContain('This is your public profile')
    expect(banner.text()).toContain('this is how other people see you')

    const targets = banner.findAllComponents(RouterLinkStub).map((l) => l.props('to'))
    expect(targets.some(isHomeTarget)).toBe(true)
    expect(targets.some(isSettingsTarget)).toBe(true)
    expect(banner.text()).toContain('Back to my home')
    expect(banner.text()).toContain('Edit profile')
  })

  it('matches case-insensitively on the handle', async () => {
    vi.mocked(usersApi.getPublicProfile).mockResolvedValue(profileFixture({ username: 'Ada' }))
    setAuthUser({ username: 'ada' })
    const w = mountPage()
    await flushPromises()

    expect(w.find('[data-test="self-profile-banner"]').exists()).toBe(true)
  })

  it('is absent when viewing someone else', async () => {
    vi.mocked(usersApi.getPublicProfile).mockResolvedValue(profileFixture({ username: 'ada' }))
    setAuthUser({ username: 'bob' })
    const w = mountPage()
    await flushPromises()

    expect(w.find('[data-test="self-profile-banner"]').exists()).toBe(false)
    expect(w.text()).not.toContain('This is your public profile')
  })
})
