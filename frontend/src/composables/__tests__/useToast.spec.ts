import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { useToast, toastQueue, DEFAULT_TOAST_DURATION } from '../useToast'

describe('useToast', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    // Drain the module-level queue so tests don't leak into each other.
    const toast = useToast()
    while (toastQueue.length) toast.dismiss(toastQueue[0]!.id)
    vi.useRealTimers()
  })

  it('enqueues a toast with the right message and variant', () => {
    useToast().success('Saved')
    expect(toastQueue).toHaveLength(1)
    expect(toastQueue[0]!.message).toBe('Saved')
    expect(toastQueue[0]!.variant).toBe('success')
  })

  it('tags error and info variants', () => {
    const toast = useToast()
    toast.error('Nope')
    toast.info('FYI')
    expect(toastQueue.map((t) => t.variant)).toEqual(['error', 'info'])
  })

  it('auto-dismisses after the default duration', () => {
    useToast().success('bye soon')
    expect(toastQueue).toHaveLength(1)
    vi.advanceTimersByTime(DEFAULT_TOAST_DURATION)
    expect(toastQueue).toHaveLength(0)
  })

  it('can be dismissed manually before the timer fires', () => {
    const id = useToast().error('dismiss me')
    expect(toastQueue).toHaveLength(1)
    useToast().dismiss(id)
    expect(toastQueue).toHaveLength(0)
    // Advancing time must not throw or double-remove.
    vi.advanceTimersByTime(DEFAULT_TOAST_DURATION)
    expect(toastQueue).toHaveLength(0)
  })

  it('does not auto-dismiss when duration is 0 (sticky)', () => {
    useToast().info('sticky', 0)
    vi.advanceTimersByTime(DEFAULT_TOAST_DURATION * 3)
    expect(toastQueue).toHaveLength(1)
  })

  it('returns increasing ids for successive toasts', () => {
    const a = useToast().success('a')
    const b = useToast().success('b')
    expect(b).toBeGreaterThan(a)
  })
})
