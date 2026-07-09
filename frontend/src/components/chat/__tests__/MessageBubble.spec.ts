import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { setActivePinia, createPinia, type Pinia } from 'pinia'
import MessageBubble from '../MessageBubble.vue'
import UserAvatar from '@/components/ui/UserAvatar.vue'
import AppIcon from '@/components/ui/AppIcon.vue'
import { useAuthStore } from '@/stores/auth'
import type { MessageInfo } from '@/types'

let pinia: Pinia

beforeEach(() => {
  pinia = createPinia()
  setActivePinia(pinia)
  const auth = useAuthStore()
  auth.user = {
    id: 1,
    email: 'ada@example.com',
    full_name: 'Ada Lovelace',
    username: 'ada',
    avatar_url: null,
    has_gemini_key: true,
    is_admin: false,
  }
  // jsdom has no clipboard by default.
  Object.assign(navigator, {
    clipboard: { writeText: vi.fn().mockResolvedValue(undefined) },
  })
})

afterEach(() => {
  vi.clearAllMocks()
})

function msg(overrides: Partial<MessageInfo> = {}): MessageInfo {
  return {
    id: 1,
    role: 'assistant',
    content: 'Hello there',
    sources: null,
    created_at: '2026-07-09T14:32:00Z',
    ...overrides,
  }
}

function mountBubble(message: MessageInfo, renderedHtml = '<p>Hello there</p>') {
  return mount(MessageBubble, {
    props: { message, renderedHtml },
    global: { plugins: [pinia] },
  })
}

describe('MessageBubble — avatars (DECISIONS D4)', () => {
  it('renders the UserAvatar for a user message (no sparkles)', () => {
    const wrapper = mountBubble(msg({ role: 'user', content: 'my question' }))
    expect(wrapper.findComponent(UserAvatar).exists()).toBe(true)
    const hasSparkles = wrapper
      .findAllComponents(AppIcon)
      .some((c) => c.props('name') === 'sparkles')
    expect(hasSparkles).toBe(false)
  })

  it('renders the sparkles mark for an assistant message (no UserAvatar)', () => {
    const wrapper = mountBubble(msg({ role: 'assistant' }))
    expect(wrapper.findComponent(UserAvatar).exists()).toBe(false)
    const hasSparkles = wrapper
      .findAllComponents(AppIcon)
      .some((c) => c.props('name') === 'sparkles')
    expect(hasSparkles).toBe(true)
  })
})

describe('MessageBubble — timestamp', () => {
  it('shows a formatted timestamp with a full-datetime title', () => {
    const wrapper = mountBubble(msg())
    const expected = new Date('2026-07-09T14:32:00Z').toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
    })
    expect(wrapper.text()).toContain(expected)
  })
})

describe('MessageBubble — copy (assistant only)', () => {
  it('copies the message content to the clipboard', async () => {
    const wrapper = mountBubble(msg({ content: 'Copy me please' }))
    await wrapper.get('[aria-label="Copy message"]').trigger('click')
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith('Copy me please')
  })

  it('shows no copy button on a user message', () => {
    const wrapper = mountBubble(msg({ role: 'user', content: 'hi' }))
    expect(wrapper.find('[aria-label="Copy message"]').exists()).toBe(false)
  })
})

describe('MessageBubble — retry (failed assistant turn)', () => {
  it('shows Retry on an errored assistant message and emits retry on click', async () => {
    const wrapper = mountBubble(msg({ content: 'Error: generation failed' }))
    const retry = wrapper.get('[aria-label="Retry the last message"]')
    await retry.trigger('click')
    expect(wrapper.emitted('retry')).toHaveLength(1)
  })

  it('does not show Retry on a normal assistant message', () => {
    const wrapper = mountBubble(msg({ content: 'A perfectly good answer.' }))
    expect(wrapper.find('[aria-label="Retry the last message"]').exists()).toBe(false)
  })
})
