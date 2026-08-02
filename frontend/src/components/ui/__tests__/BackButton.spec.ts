import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, RouterLinkStub } from '@vue/test-utils'
import BackButton from '../BackButton.vue'

const back = vi.fn()
const replace = vi.fn()

vi.mock('vue-router', async () => {
  const actual = await vi.importActual<typeof import('vue-router')>('vue-router')
  return { ...actual, useRouter: () => ({ back, replace }) }
})

function mountButton(props: Record<string, unknown> = {}) {
  return mount(BackButton, {
    props,
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
}

/** vue-router writes `{ back: <path> }` into history.state when IT pushed the entry. */
function setHistoryState(state: unknown) {
  Object.defineProperty(window.history, 'state', { value: state, configurable: true })
}

describe('BackButton', () => {
  beforeEach(() => {
    back.mockClear()
    replace.mockClear()
  })
  afterEach(() => {
    setHistoryState(null)
  })

  it('renders a RouterLink (and never touches history) when `to` is given', async () => {
    const w = mountButton({ to: '/space/ada/algebra' })
    const link = w.findComponent(RouterLinkStub)
    expect(link.exists()).toBe(true)
    expect(link.props('to')).toBe('/space/ada/algebra')
    expect(w.find('button').exists()).toBe(false)
    await link.trigger('click')
    expect(back).not.toHaveBeenCalled()
    expect(replace).not.toHaveBeenCalled()
  })

  it('calls router.back() when the app owns the previous history entry', async () => {
    setHistoryState({ back: '/library', current: '/u/ada' })
    const w = mountButton()
    await w.find('button').trigger('click')
    expect(back).toHaveBeenCalledTimes(1)
    expect(replace).not.toHaveBeenCalled()
  })

  it('replaces with the fallback when history has no in-app entry', async () => {
    setHistoryState({ back: null, current: '/u/ada' })
    const w = mountButton()
    await w.find('button').trigger('click')
    expect(back).not.toHaveBeenCalled()
    expect(replace).toHaveBeenCalledWith({ name: 'home' })
  })

  it('replaces with an explicit fallback, and survives a null history.state', async () => {
    setHistoryState(null)
    const w = mountButton({ fallback: { name: 'library' } })
    await w.find('button').trigger('click')
    expect(back).not.toHaveBeenCalled()
    expect(replace).toHaveBeenCalledWith({ name: 'library' })
  })

  it('shows "Back" by default and a custom label when given', () => {
    expect(mountButton().text()).toBe('Back')
    expect(mountButton({ label: 'Back to space' }).text()).toBe('Back to space')
  })

  it('hides the label but keeps an aria-label when showLabel is false', () => {
    const w = mountButton({ label: 'Back to space', showLabel: false })
    expect(w.text()).toBe('')
    expect(w.find('button').attributes('aria-label')).toBe('Back to space')
  })
})
