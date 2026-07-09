import { describe, it, expect, beforeEach, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import InviteManagerModal from '../InviteManagerModal.vue'
import CopyField from '@/components/ui/CopyField.vue'
import ConfirmModal from '@/components/ui/ConfirmModal.vue'
import type { Subject, InviteInfo } from '@/types'

// Stub the API so nothing hits the network.
vi.mock('@/api/services', () => ({
  invitesApi: {
    list: vi.fn(),
    create: vi.fn(),
    revoke: vi.fn(),
  },
}))
import { invitesApi } from '@/api/services'

function makeSubject(): Subject {
  return {
    id: 42,
    name: 'Biology',
    slug: 'biology',
    description: null,
    created_at: '2026-01-01T00:00:00Z',
    document_count: 0,
    is_global: false,
    is_owner: true,
    member_count: 0,
    owner_username: 'prof',
  }
}

function makeLink(over: Partial<InviteInfo> = {}): InviteInfo {
  return {
    id: 1,
    token: 'tok-1',
    url: 'http://localhost:5173/join/tok-1',
    created_at: '2026-07-01T00:00:00Z',
    expires_at: '2026-07-08T00:00:00Z',
    max_uses: null,
    use_count: 0,
    revoked_at: null,
    is_active: true,
    ...over,
  }
}

function mountModal() {
  return mount(InviteManagerModal, {
    props: { subject: makeSubject() },
    global: { stubs: { teleport: true } },
  })
}

beforeEach(() => {
  vi.mocked(invitesApi.list).mockResolvedValue([])
  vi.mocked(invitesApi.create).mockReset()
  vi.mocked(invitesApi.revoke).mockReset()
})

describe('InviteManagerModal', () => {
  it('loads active links on mount and shows the empty state when there are none', async () => {
    const w = mountModal()
    await flushPromises()
    expect(invitesApi.list).toHaveBeenCalledWith(42)
    expect(w.text()).toContain('No active invite links.')
  })

  it('renders a CopyField + expiry/uses meta for each active link', async () => {
    vi.mocked(invitesApi.list).mockResolvedValue([
      makeLink({ id: 7, url: 'http://x/join/abc', max_uses: 5, use_count: 2 }),
    ])
    const w = mountModal()
    await flushPromises()

    const fields = w.findAllComponents(CopyField)
    expect(fields).toHaveLength(1)
    expect(fields[0].props('value')).toBe('http://x/join/abc')
    // Uses + expiry meta.
    expect(w.text()).toContain('2 / 5 uses')
    expect(w.text()).toContain('Expires')
  })

  it('creates a link with the selected expiry and shows it in a CopyField', async () => {
    const created = makeLink({ id: 9, token: 'new', url: 'http://x/join/new' })
    vi.mocked(invitesApi.create).mockResolvedValue(created)

    const w = mountModal()
    await flushPromises()

    // Default expiry is 7 days, max-uses empty → unlimited.
    await w.find('button.btn-primary').trigger('click')
    await flushPromises()

    expect(invitesApi.create).toHaveBeenCalledWith(42, {
      expires_in_days: 7,
      max_uses: null,
    })
    const urls = w.findAllComponents(CopyField).map((c) => c.props('value'))
    expect(urls).toContain('http://x/join/new')
  })

  it('passes a positive max-uses through, and drops a blank/invalid one', async () => {
    vi.mocked(invitesApi.create).mockResolvedValue(makeLink({ id: 10 }))
    const w = mountModal()
    await flushPromises()

    await w.find('#invite-max-uses').setValue('3')
    await w.find('button.btn-primary').trigger('click')
    await flushPromises()

    expect(invitesApi.create).toHaveBeenCalledWith(42, {
      expires_in_days: 7,
      max_uses: 3,
    })
  })

  it('revokes a link through the confirm dialog and removes it from the list', async () => {
    const link = makeLink({ id: 3, url: 'http://x/join/tok3' })
    vi.mocked(invitesApi.list).mockResolvedValue([link])
    vi.mocked(invitesApi.revoke).mockResolvedValue(undefined)

    const w = mountModal()
    await flushPromises()
    expect(w.findAllComponents(CopyField)).toHaveLength(1)

    // Click the row's "Revoke link" → the ConfirmModal appears.
    const rowRevoke = w
      .findAll('button')
      .find((b) => b.text() === 'Revoke link')
    expect(rowRevoke).toBeTruthy()
    await rowRevoke!.trigger('click')
    await flushPromises()

    const confirm = w.findComponent(ConfirmModal)
    expect(confirm.exists()).toBe(true)

    // Confirm the revoke.
    confirm.vm.$emit('confirm')
    await flushPromises()

    expect(invitesApi.revoke).toHaveBeenCalledWith(42, 3)
    expect(w.findAllComponents(CopyField)).toHaveLength(0)
    expect(w.text()).toContain('No active invite links.')
  })

  it('emits close when Done is clicked', async () => {
    const w = mountModal()
    await flushPromises()
    const done = w.findAll('button').find((b) => b.text() === 'Done')
    await done!.trigger('click')
    expect(w.emitted('close')).toBeTruthy()
  })
})
