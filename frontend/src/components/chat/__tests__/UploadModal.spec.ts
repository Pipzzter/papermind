import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { mount, flushPromises, type VueWrapper } from '@vue/test-utils'
import { setActivePinia, createPinia } from 'pinia'
import UploadModal from '../UploadModal.vue'
import ProviderPicker from '@/components/ui/ProviderPicker.vue'
import { useAuthStore } from '@/stores/auth'
import type { AiProvider, User } from '@/types'

// The modal uploads through the materials store; mock it so no API call is
// made. `vi.hoisted` lets the (hoisted) vi.mock factory reference the spy.
const { uploadDocument } = vi.hoisted(() => ({ uploadDocument: vi.fn() }))
vi.mock('@/stores/materials', () => ({
  useMaterialsStore: () => ({ uploadDocument }),
}))

/** A profile holding exactly the given provider keys. */
function userWith(providers: AiProvider[]): User {
  return {
    id: 1,
    email: 'ada@example.com',
    full_name: 'Ada Lovelace',
    username: 'ada',
    avatar_url: null,
    bio: null,
    github_url: null,
    is_admin: false,
    has_gemini_key: providers.includes('gemini'),
    has_openai_key: providers.includes('openai'),
    ai_provider: providers[0] ?? null,
    available_providers: providers,
  } as unknown as User
}

/**
 * Pinia is required now that the modal renders ProviderPicker, which reads the
 * auth store to decide whether there is anything to pick. Default to a single
 * provider so the picker stays hidden and the pre-existing assertions about the
 * modal's own controls are unaffected.
 */
beforeEach(() => {
  setActivePinia(createPinia())
  useAuthStore().user = userWith(['openai'])
})

// RouterLink is only rendered inside the (unshown) key banner, but stub it so a
// stray render never warns about an unresolved component.
const RouterLinkStub = { template: '<a><slot /></a>' }

const mounted: VueWrapper[] = []

function mountModal(props: Record<string, unknown> = {}) {
  const wrapper = mount(UploadModal, {
    props: { subjectId: 1, subjectIsGlobal: false, ...props },
    global: { stubs: { RouterLink: RouterLinkStub } },
    attachTo: document.body,
  })
  mounted.push(wrapper)
  return wrapper
}

/** Simulate choosing files through the hidden <input type=file>. */
async function selectFiles(wrapper: VueWrapper, files: File[]) {
  const input = wrapper.find('input[type="file"]')
  Object.defineProperty(input.element, 'files', { value: files, configurable: true })
  await input.trigger('change')
}

afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount()
  document.body.innerHTML = ''
  vi.clearAllMocks()
})

/**
 * fixes-v5 #9. The control is real but its old labels ("Only me" / "Shared with
 * everyone") lied: `is_global` only hides a document from a NON-MEMBER browsing
 * a public space — every member sees everything either way. ORCHESTRATOR C2
 * freezes the replacement wording, which is shared with `DocumentRow`'s toggle.
 */
describe('UploadModal — visibility control (ORCHESTRATOR C2)', () => {
  it('hides the choice and explains why in a private space', () => {
    const wrapper = mountModal({ subjectIsGlobal: false })
    expect(wrapper.find('[data-testid="visibility-control"]').exists()).toBe(false)
    const note = wrapper.find('[data-testid="private-note"]')
    expect(note.exists()).toBe(true)
    expect(note.text()).toBe('This space is private, so materials are visible to its members only.')
  })

  it('shows the C2 choice in a public space, defaulting to Members only', () => {
    const wrapper = mountModal({ subjectIsGlobal: true })
    const control = wrapper.find('[data-testid="visibility-control"]')
    expect(control.exists()).toBe(true)
    expect(wrapper.find('[data-testid="private-note"]').exists()).toBe(false)

    const radios = control.findAll('input[type="radio"]')
    expect(radios).toHaveLength(2)
    expect(control.text()).toContain('Members only')
    expect(control.text()).toContain('Everyone who joins this space can see it.')
    expect(control.text()).toContain('Visible to visitors')
    expect(control.text()).toContain(
      'Anyone browsing this public space can see it, without joining.',
    )

    // Default is the narrower scope (members only).
    const members = wrapper.find('input[value="members"]').element as HTMLInputElement
    const visitors = wrapper.find('input[value="visitors"]').element as HTMLInputElement
    expect(members.checked).toBe(true)
    expect(visitors.checked).toBe(false)
  })

  it('never calls a document "private" or "only me"', () => {
    const text = mountModal({ subjectIsGlobal: true }).text()
    expect(text).not.toMatch(/Only me/i)
    // "private" may only be said about the SPACE, and this space is public.
    expect(text).not.toMatch(/private/i)
  })
})

describe('UploadModal — per-file progress + upload', () => {
  it('lists selected files as Ready then marks each Done after upload', async () => {
    uploadDocument.mockResolvedValue({ id: 10 })
    const wrapper = mountModal({ subjectIsGlobal: false })

    const file = new File([new Uint8Array([1, 2, 3])], 'notes.pdf', {
      type: 'application/pdf',
    })
    await selectFiles(wrapper, [file])
    expect(wrapper.text()).toContain('notes.pdf')
    expect(wrapper.text()).toContain('Ready')

    await wrapper.find('[data-testid="upload-submit"]').trigger('click')
    await flushPromises()

    // Private space => is_global forced false, folder null. The trailing null is
    // the provider override: with one key there is nothing to pick, so the
    // request carries no override and the server uses the account default.
    expect(uploadDocument).toHaveBeenCalledTimes(1)
    expect(uploadDocument).toHaveBeenCalledWith(1, file, false, null, null)
    expect(wrapper.text()).toContain('Done')
    expect(wrapper.emitted('uploaded')).toBeTruthy()
  })

  it('skips unsupported files with a note', async () => {
    const wrapper = mountModal({ subjectIsGlobal: false })
    const bad = new File([new Uint8Array([1])], 'malware.exe')
    await selectFiles(wrapper, [bad])
    expect(wrapper.text()).toContain('Skipped 1 unsupported file')
    // Nothing to upload.
    expect(wrapper.find('[data-testid="upload-submit"]').attributes('disabled')).toBeDefined()
  })

  it('passes is_global=true when "Visible to visitors" is chosen in a public space', async () => {
    uploadDocument.mockResolvedValue({ id: 11 })
    const wrapper = mountModal({ subjectIsGlobal: true })

    await wrapper.find('input[value="visitors"]').setValue()
    const file = new File([new Uint8Array([1])], 'diagram.png', { type: 'image/png' })
    await selectFiles(wrapper, [file])
    await wrapper.find('[data-testid="upload-submit"]').trigger('click')
    await flushPromises()

    expect(uploadDocument).toHaveBeenCalledWith(1, file, true, null, null)
  })
})

describe('UploadModal — provider picker', () => {
  it('hides the picker when only one provider has a key', () => {
    const wrapper = mountModal()
    expect(wrapper.findComponent(ProviderPicker).exists()).toBe(true)
    // The component renders, but with nothing to choose it draws no controls.
    expect(wrapper.find('[data-testid="provider-picker"]').exists()).toBe(false)
  })

  it('sends the chosen provider with the upload when both keys exist', async () => {
    useAuthStore().user = userWith(['gemini', 'openai'])
    const wrapper = mountModal()

    const picker = wrapper.findComponent(ProviderPicker)
    expect(wrapper.find('[data-testid="provider-picker"]').exists()).toBe(true)
    // Simulate choosing the non-default provider.
    picker.vm.$emit('update:modelValue', 'openai')
    await flushPromises()

    const file = new File(['%PDF-1.4'], 'notes.pdf', { type: 'application/pdf' })
    await selectFiles(wrapper, [file])
    await wrapper.find('[data-testid="upload-submit"]').trigger('click')
    await flushPromises()

    expect(uploadDocument).toHaveBeenCalledWith(1, file, false, null, 'openai')
  })
})
