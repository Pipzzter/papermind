/**
 * useToast — app-wide transient feedback (CONTRACTS C7 / DECISIONS D8).
 *
 * A tiny module-level reactive queue (no Pinia needed — toasts are ephemeral UI
 * state, not app state). `<ToastHost>` (mounted once in App.vue) renders the
 * queue; any component calls `useToast()` to enqueue.
 *
 *   const toast = useToast()
 *   toast.success('Space published')
 *   toast.error("Couldn't reach the server")
 *   toast.info('Saved', 6000)        // optional custom duration (ms)
 *
 * Toasts auto-dismiss after ~4s and can be dismissed manually (the close button
 * in ToastHost, or `toast.dismiss(id)`). Pass a duration of 0 to disable
 * auto-dismiss (sticky until closed).
 */
import { reactive, readonly, type DeepReadonly } from 'vue'

export type ToastVariant = 'success' | 'error' | 'info'

export interface Toast {
  id: number
  message: string
  variant: ToastVariant
}

/** Default auto-dismiss delay in milliseconds. */
export const DEFAULT_TOAST_DURATION = 4000

const toasts = reactive<Toast[]>([])
const timers = new Map<number, ReturnType<typeof setTimeout>>()
let nextId = 1

/** Remove a toast (and clear its pending auto-dismiss timer) by id. */
function dismiss(id: number): void {
  const index = toasts.findIndex((t) => t.id === id)
  if (index !== -1) toasts.splice(index, 1)
  const timer = timers.get(id)
  if (timer !== undefined) {
    clearTimeout(timer)
    timers.delete(id)
  }
}

function enqueue(
  message: string,
  variant: ToastVariant,
  duration: number = DEFAULT_TOAST_DURATION,
): number {
  const id = nextId++
  toasts.push({ id, message, variant })
  if (duration > 0) {
    timers.set(
      id,
      setTimeout(() => dismiss(id), duration),
    )
  }
  return id
}

/**
 * Read-only view of the live queue, for `<ToastHost>` to render. Exposed
 * separately from `useToast()` so callers don't accidentally mutate the array.
 */
export const toastQueue: DeepReadonly<Toast[]> = readonly(toasts)

export function useToast() {
  return {
    /** Show a success toast; returns its id. */
    success: (message: string, duration?: number) =>
      enqueue(message, 'success', duration),
    /** Show an error toast; returns its id. */
    error: (message: string, duration?: number) =>
      enqueue(message, 'error', duration),
    /** Show an info toast; returns its id. */
    info: (message: string, duration?: number) =>
      enqueue(message, 'info', duration),
    /** Dismiss a toast by id (used by the host's close button). */
    dismiss,
  }
}
