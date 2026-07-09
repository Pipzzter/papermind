import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises, RouterLinkStub } from '@vue/test-utils'
import { setActivePinia, createPinia, type Pinia } from 'pinia'
import { useAuthStore } from '@/stores/auth'
import UserProfilePage from '../UserProfilePage.vue'
import { usersApi } from '@/api/services'
import { ApiError } from '@/api/client'
import type { PublicProfile, User } from '@/types'

// Stub the API layer so nothing hits the network.
vi.mock('@/api/services', () => ({
  usersApi: { getPublicProfile: vi.fn() },
}))

// The page reads route.params.username via useRoute; drive it with a mutable handle.
let mockHandle = 'ada'
vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return { ...actual, useRoute: () => ({ params: { username: mockHandle } }) }
})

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

function mountPage() {
  return mount(UserProfilePage, {
    global: {
      plugins: [pinia],
      stubs: {
        RouterLink: RouterLinkStub,
        UserAvatar: true,
        BrandMark: true,
        LibrarySubjectCard: true,
        AppIcon: true,
      },
    },
  })
}

function setAuthUser(user: Partial<User> | null) {
  const auth = useAuthStore()
  auth.user = user as User | null
}

beforeEach(() => {
  pinia = createPinia()
  setActivePinia(pinia)
  mockHandle = 'ada'
  vi.mocked(usersApi.getPublicProfile).mockReset()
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

  it('shows "Edit profile" only when viewing yourself', async () => {
    vi.mocked(usersApi.getPublicProfile).mockResolvedValue(profileFixture({ username: 'ada' }))
    setAuthUser({ username: 'ada' })
    const w = mountPage()
    await flushPromises()

    const editLinks = w
      .findAllComponents(RouterLinkStub)
      .filter((l) => l.props('to') === '/profile')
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
      .filter((l) => l.props('to') === '/profile')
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
