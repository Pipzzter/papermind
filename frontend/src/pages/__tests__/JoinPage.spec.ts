import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises, RouterLinkStub } from '@vue/test-utils'
import JoinPage from '../JoinPage.vue'
import type { InvitePreview } from '@/types'

// Shared, mutable mock state (hoisted above the vi.mock factories).
const h = vi.hoisted(() => ({
  authed: false,
  token: 'tok123',
  replace: vi.fn(),
  preview: vi.fn(),
  accept: vi.fn(),
}))

vi.mock('@/api/services', () => ({
  invitesApi: { preview: h.preview, accept: h.accept },
}))

vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    get isAuthenticated() {
      return h.authed
    },
  }),
}))

vi.mock('vue-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue-router')>()
  return {
    ...actual,
    useRoute: () => ({ params: { token: h.token }, fullPath: `/join/${h.token}` }),
    useRouter: () => ({ replace: h.replace }),
  }
})

function previewObj(over: Partial<InvitePreview> = {}): InvitePreview {
  return {
    subject_name: 'Biology',
    owner: { id: 1, username: 'prof', full_name: 'Prof X', avatar_url: null },
    member_count: 3,
    valid: true,
    reason: null,
    already_member: false,
    ...over,
  }
}

function mountJoin() {
  return mount(JoinPage, {
    global: { stubs: { RouterLink: RouterLinkStub, BrandMark: true } },
  })
}

beforeEach(() => {
  h.authed = false
  h.token = 'tok123'
  h.replace.mockReset()
  h.preview.mockReset()
  h.accept.mockReset()
})

describe('JoinPage', () => {
  it('guest sees sign-in / create-account CTAs carrying ?redirect back to /join', async () => {
    h.authed = false
    h.preview.mockResolvedValue(previewObj())
    const w = mountJoin()
    await flushPromises()

    expect(w.text()).toContain('Biology')
    expect(w.text()).toContain('invited you to join')
    expect(w.text()).toContain('3 members')

    const links = w.findAllComponents(RouterLinkStub)
    const login = links.find((l) => (l.props('to') as { path?: string })?.path === '/login')
    const register = links.find((l) => (l.props('to') as { path?: string })?.path === '/register')
    expect(login).toBeTruthy()
    expect(register).toBeTruthy()
    expect((login!.props('to') as { query: { redirect: string } }).query.redirect).toBe(
      '/join/tok123',
    )
    expect((register!.props('to') as { query: { redirect: string } }).query.redirect).toBe(
      '/join/tok123',
    )
    // No Join button for a guest.
    expect(w.findAll('button').some((b) => b.text().includes('Join space'))).toBe(false)
  })

  it('authed non-member sees Join space; clicking accepts and routes to the space', async () => {
    h.authed = true
    h.preview.mockResolvedValue(previewObj({ already_member: false }))
    h.accept.mockResolvedValue({
      subject_id: 5,
      owner_username: 'prof',
      slug: 'biology',
      name: 'Biology',
      already_member: false,
    })

    const w = mountJoin()
    await flushPromises()

    const joinBtn = w.findAll('button').find((b) => b.text().includes('Join space'))
    expect(joinBtn).toBeTruthy()
    await joinBtn!.trigger('click')
    await flushPromises()

    expect(h.accept).toHaveBeenCalledWith('tok123')
    expect(h.replace).toHaveBeenCalledWith('/space/prof/biology')
  })

  it('authed member sees the already-in-space state and an Open space button', async () => {
    h.authed = true
    h.preview.mockResolvedValue(previewObj({ already_member: true }))
    h.accept.mockResolvedValue({
      subject_id: 5,
      owner_username: 'prof',
      slug: 'biology',
      name: 'Biology',
      already_member: true,
    })

    const w = mountJoin()
    await flushPromises()

    expect(w.text()).toContain("You're already in this space")
    const openBtn = w.findAll('button').find((b) => b.text().includes('Open space'))
    expect(openBtn).toBeTruthy()
    await openBtn!.trigger('click')
    await flushPromises()
    expect(h.replace).toHaveBeenCalledWith('/space/prof/biology')
  })

  it('shows the invalid card with a reason for an expired link', async () => {
    h.authed = true
    h.preview.mockResolvedValue(previewObj({ valid: false, reason: 'expired' }))
    const w = mountJoin()
    await flushPromises()

    expect(w.text()).toContain('Invite unavailable')
    expect(w.text()).toContain('This invite link has expired.')
    expect(w.findAll('button').some((b) => b.text().includes('Join space'))).toBe(false)
  })

  it('shows the invalid card when the token is unknown (preview 404s)', async () => {
    h.authed = false
    h.preview.mockRejectedValue(new Error('not found'))
    const w = mountJoin()
    await flushPromises()

    expect(w.text()).toContain('Invite unavailable')
    expect(w.text()).toContain('This invite link is not valid.')
  })

  it('falls back to Home when the accepted space owner has no handle', async () => {
    h.authed = true
    h.preview.mockResolvedValue(previewObj({ already_member: false }))
    h.accept.mockResolvedValue({
      subject_id: 5,
      owner_username: null,
      slug: 'biology',
      name: 'Biology',
      already_member: false,
    })
    const w = mountJoin()
    await flushPromises()
    await w.findAll('button').find((b) => b.text().includes('Join space'))!.trigger('click')
    await flushPromises()
    // Not Discover: it queries with `exclude_mine`, so the space just joined
    // would be missing from the list the user lands on (v5 integration).
    expect(h.replace).toHaveBeenCalledWith({ name: 'home' })
  })
})
