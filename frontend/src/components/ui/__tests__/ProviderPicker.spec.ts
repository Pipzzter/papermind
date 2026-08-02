import { describe, it, expect, beforeEach } from 'vitest'
import { mount } from '@vue/test-utils'
import { setActivePinia, createPinia } from 'pinia'
import ProviderPicker from '../ProviderPicker.vue'
import { useAuthStore } from '@/stores/auth'
import type { AiProvider, User } from '@/types'

/**
 * A profile holding exactly `providers`, defaulting to the first one — the same
 * shape `GET /users/me` returns (`available_providers` is server-computed).
 */
function userWith(providers: AiProvider[], aiProvider?: AiProvider | null): User {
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
    ai_provider: aiProvider !== undefined ? aiProvider : (providers[0] ?? null),
    available_providers: providers,
  } as unknown as User
}

function mountPicker(providers: AiProvider[], modelValue: AiProvider | null = null) {
  useAuthStore().user = userWith(providers)
  return mount(ProviderPicker, { props: { modelValue } })
}

beforeEach(() => {
  setActivePinia(createPinia())
})

describe('ProviderPicker — visibility', () => {
  it('renders nothing when the user has no provider key', () => {
    const wrapper = mountPicker([])
    expect(wrapper.find('[data-testid="provider-picker"]').exists()).toBe(false)
  })

  it('renders nothing with a single provider — there is nothing to choose', () => {
    const wrapper = mountPicker(['openai'])
    expect(wrapper.find('[data-testid="provider-picker"]').exists()).toBe(false)
  })

  it('renders one segment per provider once two keys exist', () => {
    const wrapper = mountPicker(['gemini', 'openai'])
    expect(wrapper.find('[data-testid="provider-picker"]').exists()).toBe(true)
    expect(wrapper.findAll('input[type="radio"]')).toHaveLength(2)
    expect(wrapper.text()).toContain('Gemini')
    expect(wrapper.text()).toContain('OpenAI')
  })
})

describe('ProviderPicker — selection', () => {
  it('shows the account default as selected when no override is set', () => {
    const wrapper = mountPicker(['gemini', 'openai'])
    const radios = wrapper.findAll('input[type="radio"]')
    // availableProviders order is openai-first; the default here is gemini.
    const checked = radios.filter((r) => (r.element as HTMLInputElement).checked)
    expect(checked).toHaveLength(1)
    expect((checked[0].element as HTMLInputElement).value).toBe('gemini')
  })

  it('emits the provider id when picking the NON-default option', async () => {
    const wrapper = mountPicker(['gemini', 'openai'])
    const openai = wrapper
      .findAll('input[type="radio"]')
      .find((r) => (r.element as HTMLInputElement).value === 'openai')!
    await openai.trigger('change')

    expect(wrapper.emitted('update:modelValue')).toBeTruthy()
    expect(wrapper.emitted('update:modelValue')![0]).toEqual(['openai'])
  })

  it('emits null when picking the account default', async () => {
    // Start with an explicit override so choosing the default is a real change.
    const wrapper = mountPicker(['gemini', 'openai'], 'openai')
    const gemini = wrapper
      .findAll('input[type="radio"]')
      .find((r) => (r.element as HTMLInputElement).value === 'gemini')!
    await gemini.trigger('change')

    // null means "use my account default" — keeps redundant overrides out of
    // request bodies so changing the default later actually takes effect.
    expect(wrapper.emitted('update:modelValue')![0]).toEqual([null])
  })

  it('marks which option is the account default', () => {
    const wrapper = mountPicker(['gemini', 'openai'])
    const markers = wrapper.findAll('[data-testid="provider-default-marker"]')
    expect(markers).toHaveLength(1)
    expect(wrapper.text()).toContain('(account default)')
  })

  it('emits nothing while disabled', async () => {
    useAuthStore().user = userWith(['gemini', 'openai'])
    const wrapper = mount(ProviderPicker, {
      props: { modelValue: null, disabled: true },
    })
    const openai = wrapper
      .findAll('input[type="radio"]')
      .find((r) => (r.element as HTMLInputElement).value === 'openai')!
    await openai.trigger('change')

    expect(wrapper.emitted('update:modelValue')).toBeFalsy()
  })
})

describe('ProviderPicker — labelling', () => {
  it('uses the supplied label as the legend', () => {
    useAuthStore().user = userWith(['gemini', 'openai'])
    const wrapper = mount(ProviderPicker, {
      props: { modelValue: null, label: 'Generate with' },
    })
    expect(wrapper.find('legend').text()).toBe('Generate with')
  })

  it('falls back to an sr-only legend when no label is given', () => {
    const wrapper = mountPicker(['gemini', 'openai'])
    const legend = wrapper.find('legend')
    expect(legend.classes()).toContain('sr-only')
    expect(legend.text()).toBe('AI model for this request')
  })
})
