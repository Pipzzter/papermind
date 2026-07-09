import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises, RouterLinkStub } from '@vue/test-utils'
import { setActivePinia, createPinia } from 'pinia'
import ProfilePage from '../ProfilePage.vue'
import { usersApi, subjectsApi } from '@/api/services'
import { ApiError } from '@/api/client'
import type { User } from '@/types'

const toast = { success: vi.fn(), error: vi.fn(), info: vi.fn(), dismiss: vi.fn() }
vi.mock('@/composables/useToast', () => ({ useToast: () => toast }))

vi.mock('@/api/services', () => ({
  authApi: {},
  usersApi: {
    me: vi.fn(),
    updateProfile: vi.fn(),
    setGeminiKey: vi.fn(),
    removeGeminiKey: vi.fn(),
    getGeminiKey: vi.fn(),
  },
  subjectsApi: { list: vi.fn() },
}))

const USER: User = {
  id: 1,
  email: 'ada@x.com',
  full_name: 'Ada',
  username: 'ada',
  avatar_url: null,
  bio: 'seed bio',
  github_url: 'https://github.com/ada',
  has_gemini_key: false,
  is_admin: false,
}

function mountPage() {
  return mount(ProfilePage, {
    global: {
      plugins: [createPinia()],
      stubs: {
        RouterLink: RouterLinkStub,
        AppIcon: true,
        AlertBanner: true,
        UserAvatar: true,
        SubjectMembers: true,
        NewSubjectModal: true,
        ConfirmModal: true,
      },
    },
  })
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.clearAllMocks()
  vi.mocked(usersApi.me).mockResolvedValue({ ...USER })
  vi.mocked(usersApi.updateProfile).mockResolvedValue({ ...USER })
  vi.mocked(subjectsApi.list).mockResolvedValue({ subjects: [] })
})

describe('ProfilePage — public profile editing block', () => {
  it('retitles the page to Account', async () => {
    const w = mountPage()
    await flushPromises()
    expect(w.find('h1').text()).toBe('Account')
  })

  it('seeds the bio + GitHub fields from the loaded user', async () => {
    const w = mountPage()
    await flushPromises()
    const bio = w.find('#profile-bio').element as HTMLTextAreaElement
    expect(bio.value).toBe('seed bio')
    const github = w.find('#profile-github').element as HTMLInputElement
    expect(github.value).toBe('https://github.com/ada')
  })

  it('renders a "View public profile" link to /u/:username', async () => {
    const w = mountPage()
    await flushPromises()
    const link = w
      .findAllComponents(RouterLinkStub)
      .find((l) => l.props('to') === '/u/ada')
    expect(link).toBeTruthy()
  })

  it('saves the profile via usersApi.updateProfile and toasts', async () => {
    const w = mountPage()
    await flushPromises()

    await w.find('#profile-bio').setValue('new bio')
    await w.find('form.space-y-4').trigger('submit')
    await flushPromises()

    expect(usersApi.updateProfile).toHaveBeenCalledWith({
      bio: 'new bio',
      github_url: 'https://github.com/ada',
    })
    expect(toast.success).toHaveBeenCalled()
  })

  it('maps a 422 to a GitHub field error and does not toast success', async () => {
    vi.mocked(usersApi.updateProfile).mockRejectedValueOnce(
      new ApiError('Enter a GitHub profile URL or username', 422),
    )
    const w = mountPage()
    await flushPromises()

    await w.find('#profile-github').setValue('https://evil.com/x')
    await w.find('form.space-y-4').trigger('submit')
    await flushPromises()

    expect(w.text()).toContain('Enter a GitHub profile URL or username')
    expect(toast.success).not.toHaveBeenCalled()
  })
})
