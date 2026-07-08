import { describe, it, expect, afterEach } from 'vitest'
import { mount, type VueWrapper } from '@vue/test-utils'
import AppModal from '../AppModal.vue'

// AppModal attaches a keydown listener to `document` (capture) and restores it in
// onBeforeUnmount. We MUST unmount every mounted modal between tests, otherwise
// leftover document listeners from prior tests fire on later keydown dispatches
// and interfere with focus assertions. Track + tear down here.
const mounted: VueWrapper[] = []

function mountModal(props: Record<string, unknown> = {}, slots: Record<string, string> = {}) {
  const wrapper = mount(AppModal, {
    props: { title: 'Test dialog', ...props },
    slots: {
      default: '<button class="a">A</button><button class="b">B</button>',
      ...slots,
    },
    attachTo: document.body,
  })
  mounted.push(wrapper)
  return wrapper
}

afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount()
  document.body.innerHTML = ''
})

describe('AppModal', () => {
  it('renders as an accessible dialog', () => {
    const wrapper = mountModal()
    const dialog = wrapper.get('[role="dialog"]')
    expect(dialog.attributes('aria-modal')).toBe('true')
    // Title present + associated via aria-labelledby.
    expect(wrapper.text()).toContain('Test dialog')
    expect(dialog.attributes('aria-labelledby')).toBeTruthy()
  })

  it('emits close on Escape', async () => {
    const wrapper = mountModal()
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await wrapper.vm.$nextTick()
    expect(wrapper.emitted('close')).toBeTruthy()
  })

  it('does NOT close on Escape when persistent', async () => {
    const wrapper = mountModal({ persistent: true })
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await wrapper.vm.$nextTick()
    expect(wrapper.emitted('close')).toBeFalsy()
  })

  it('emits close when the backdrop is clicked', async () => {
    const wrapper = mountModal()
    // The backdrop is the first child of the overlay (absolute inset-0).
    const backdrop = wrapper.get('.absolute.inset-0')
    await backdrop.trigger('click')
    expect(wrapper.emitted('close')).toBeTruthy()
  })

  it('traps focus: Tab from the last element wraps to the first', () => {
    const wrapper = mountModal()
    // Focusable order: the dialog's own × close button (rendered first) then the
    // slotted A/B buttons. Focus management is synchronous, so assert right after
    // the keydown (no nextTick — a stray re-render can otherwise perturb focus).
    const dialog = wrapper.get('[role="dialog"]').element as HTMLElement
    const all = Array.from(dialog.querySelectorAll<HTMLElement>('button:not([disabled])'))
    const first = all[0]!
    const last = all[all.length - 1]!
    expect(last.classList.contains('b')).toBe(true)
    last.focus()
    expect(document.activeElement).toBe(last)
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab' }))
    expect(document.activeElement).toBe(first)
  })

  it('traps focus: Shift+Tab from the first element wraps to the last', () => {
    const wrapper = mountModal()
    const dialog = wrapper.get('[role="dialog"]').element as HTMLElement
    const all = Array.from(dialog.querySelectorAll<HTMLElement>('button:not([disabled])'))
    const first = all[0]!
    const last = all[all.length - 1]!
    first.focus()
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', shiftKey: true }))
    expect(document.activeElement).toBe(last)
  })

  it('restores focus to the previously-focused element on unmount', async () => {
    const opener = document.createElement('button')
    document.body.appendChild(opener)
    opener.focus()
    expect(document.activeElement).toBe(opener)

    const wrapper = mountModal()
    wrapper.unmount()
    expect(document.activeElement).toBe(opener)
    opener.remove()
  })
})
