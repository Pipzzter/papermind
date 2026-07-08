import { describe, it, expect, afterEach, vi } from 'vitest'
import { mount, flushPromises, type VueWrapper } from '@vue/test-utils'
import UploadModal from '../UploadModal.vue'

// The modal uploads through the materials store; mock it so no API/pinia is
// needed. `vi.hoisted` lets the (hoisted) vi.mock factory reference the spy.
const { uploadDocument } = vi.hoisted(() => ({ uploadDocument: vi.fn() }))
vi.mock('@/stores/materials', () => ({
  useMaterialsStore: () => ({ uploadDocument }),
}))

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

describe('UploadModal — visibility control (DECISIONS D2)', () => {
  it('hides the choice and shows a private note in a private space', () => {
    const wrapper = mountModal({ subjectIsGlobal: false })
    expect(wrapper.find('[data-testid="visibility-control"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="private-note"]').exists()).toBe(true)
  })

  it('shows the public/private choice in a public space, defaulting to Only me', () => {
    const wrapper = mountModal({ subjectIsGlobal: true })
    const control = wrapper.find('[data-testid="visibility-control"]')
    expect(control.exists()).toBe(true)
    expect(wrapper.find('[data-testid="private-note"]').exists()).toBe(false)

    const radios = control.findAll('input[type="radio"]')
    expect(radios).toHaveLength(2)
    expect(wrapper.text()).toContain('Only me')
    expect(wrapper.text()).toContain('Shared with everyone')

    // Default is "Only me" (private) — private-by-default per D2.
    const priv = wrapper.find('input[value="private"]').element as HTMLInputElement
    const shared = wrapper.find('input[value="shared"]').element as HTMLInputElement
    expect(priv.checked).toBe(true)
    expect(shared.checked).toBe(false)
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

    // Private space => is_global forced false, folder null.
    expect(uploadDocument).toHaveBeenCalledTimes(1)
    expect(uploadDocument).toHaveBeenCalledWith(1, file, false, null)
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

  it('passes is_global=true when "Shared" is chosen in a public space', async () => {
    uploadDocument.mockResolvedValue({ id: 11 })
    const wrapper = mountModal({ subjectIsGlobal: true })

    await wrapper.find('input[value="shared"]').setValue()
    const file = new File([new Uint8Array([1])], 'diagram.png', { type: 'image/png' })
    await selectFiles(wrapper, [file])
    await wrapper.find('[data-testid="upload-submit"]').trigger('click')
    await flushPromises()

    expect(uploadDocument).toHaveBeenCalledWith(1, file, true, null)
  })
})
