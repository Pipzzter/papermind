import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, RouterLinkStub, type VueWrapper } from '@vue/test-utils'
import { setActivePinia, createPinia, type Pinia } from 'pinia'
import { useAuthStore } from '@/stores/auth'
import UserMenu from '../UserMenu.vue'
import type { User } from '@/types'

const push = vi.fn()
vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return { ...actual, useRouter: () => ({ push }) }
})

let pinia: Pinia

function makeUser(over: Partial<User> = {}): User {
  return {
    id: 1,
    email: 'ada@example.com',
    full_name: 'Ada Lovelace',
    username: 'ada',
    avatar_url: null,
    bio: null,
    github_url: null,
    has_gemini_key: false,
    is_admin: false,
    ...over,
  } as User
}

function mountMenu(user: User | null = makeUser()) {
  const w = mount(UserMenu, {
    global: {
      plugins: [pinia],
      stubs: { RouterLink: RouterLinkStub, UserAvatar: true, AppIcon: true },
    },
  })
  const auth = useAuthStore()
  auth.user = user
  return w
}

/** Open the dropdown (it is closed until the avatar trigger is clicked). */
async function open(w: VueWrapper) {
  await w.find('button[aria-haspopup="menu"]').trigger('click')
  return w
}

/** Every menu item, in DOM order, as `{ label, to }` (`to: null` for buttons). */
function items(w: VueWrapper): { label: string; to: unknown }[] {
  return w.findAll('[role="menuitem"]').map((el) => {
    const link = w.findAllComponents(RouterLinkStub).find((l) => l.element === el.element)
    return { label: el.text(), to: link ? link.props('to') : null }
  })
}

beforeEach(() => {
  pinia = createPinia()
  setActivePinia(pinia)
  push.mockReset()
})

describe('UserMenu — item order and labels (v5, report #6)', () => {
  it('lists My home · Profile settings · View as public · Log out, in that order', async () => {
    const w = await open(mountMenu())

    expect(items(w)).toEqual([
      { label: 'My home', to: '/' },
      { label: 'Profile settings', to: { name: 'settings' } },
      { label: 'View as public', to: '/u/ada' },
      { label: 'Log out', to: null },
    ])
  })

  it('drops the old confusable copy', async () => {
    const w = await open(mountMenu())
    // These read as "my profile" and sent users to the stranger-facing page.
    expect(w.text()).not.toContain('Your public profile')
    expect(w.find('[role="menu"]').text()).not.toMatch(/^Home$/m)
  })

  it('puts a divider between the account items and the public preview', async () => {
    const w = await open(mountMenu())
    const menu = w.find('[role="menu"]')
    expect(menu.find('[role="separator"]').exists()).toBe(true)

    // The separator sits after "Profile settings" and before "View as public".
    const children = Array.from(menu.element.children)
    const sepIndex = children.findIndex((c) => c.getAttribute('role') === 'separator')
    const publicIndex = children.findIndex((c) => c.textContent?.includes('View as public'))
    const settingsIndex = children.findIndex((c) => c.textContent?.includes('Profile settings'))
    expect(settingsIndex).toBeLessThan(sepIndex)
    expect(sepIndex).toBeLessThan(publicIndex)
  })

  it('hides "View as public" when the user has no handle yet', async () => {
    const w = await open(mountMenu(makeUser({ username: null })))

    expect(items(w).map((i) => i.label)).toEqual(['My home', 'Profile settings', 'Log out'])
  })

  it('names the avatar trigger for assistive tech and only toggles the menu', async () => {
    const w = mountMenu()
    const trigger = w.find('button[aria-haspopup="menu"]')

    expect(trigger.attributes('aria-label')).toBe('Account menu')
    expect(trigger.attributes('aria-expanded')).toBe('false')
    await trigger.trigger('click')
    expect(w.find('[role="menu"]').exists()).toBe(true)
    // Opening the menu must not navigate.
    expect(push).not.toHaveBeenCalled()
  })

  it('logs out and routes to login', async () => {
    const w = await open(mountMenu())
    const auth = useAuthStore()
    const logoutSpy = vi.spyOn(auth, 'logout').mockImplementation(() => {})

    await w
      .findAll('[role="menuitem"]')
      .find((el) => el.text() === 'Log out')!
      .trigger('click')

    expect(logoutSpy).toHaveBeenCalled()
    expect(push).toHaveBeenCalledWith({ name: 'login' })
  })
})
