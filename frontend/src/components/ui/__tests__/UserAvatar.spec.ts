import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import UserAvatar from '../UserAvatar.vue'

describe('UserAvatar', () => {
  it('renders an <img> when the user has an avatar_url', () => {
    const wrapper = mount(UserAvatar, {
      props: {
        user: {
          full_name: 'Ada Lovelace',
          email: 'ada@x.io',
          avatar_url: 'https://cdn.example.com/ada.png',
        },
      },
    })
    const img = wrapper.find('img')
    expect(img.exists()).toBe(true)
    expect(img.attributes('src')).toBe('https://cdn.example.com/ada.png')
    // Descriptive, name-based alt text.
    expect(img.attributes('alt')).toContain('Ada Lovelace')
    // No initial circle while the image is showing.
    expect(wrapper.find('span[role="img"]').exists()).toBe(false)
  })

  it('renders the gradient initial when there is no avatar_url', () => {
    const wrapper = mount(UserAvatar, {
      props: { user: { full_name: 'Grace Hopper', email: 'grace@x.io', avatar_url: null } },
    })
    expect(wrapper.find('img').exists()).toBe(false)
    const circle = wrapper.find('span[role="img"]')
    expect(circle.exists()).toBe(true)
    expect(circle.text()).toBe('G')
    expect(circle.classes()).toContain('accent-gradient')
  })

  it('falls back to "?" for a null user', () => {
    const wrapper = mount(UserAvatar, { props: { user: null } })
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.find('span[role="img"]').text()).toBe('?')
  })

  it('falls back to the initial when the image fails to load', async () => {
    const wrapper = mount(UserAvatar, {
      props: {
        user: { full_name: 'Ada', email: 'ada@x.io', avatar_url: 'https://bad/url.png' },
      },
    })
    expect(wrapper.find('img').exists()).toBe(true)
    await wrapper.find('img').trigger('error')
    // Broken image degrades to the initial circle rather than an empty box.
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.find('span[role="img"]').text()).toBe('A')
  })

  it('applies the size class from the size prop', () => {
    const wrapper = mount(UserAvatar, {
      props: { user: { full_name: 'Ada', email: 'ada@x.io', avatar_url: null }, size: 'lg' },
    })
    expect(wrapper.find('span[role="img"]').classes()).toContain('h-14')
  })
})
