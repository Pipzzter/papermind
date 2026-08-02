/**
 * useGreeting — the time-of-day greeting on the authed Home page (plan 03 §7).
 *
 * Deliberately uses the BROWSER's local clock (`new Date()`), not a server time
 * or a stored timezone: the user asked for "my local time", and the browser is
 * the only thing that knows it. A ticker re-reads the clock every 60s so a tab
 * left open overnight doesn't still say "Good morning" at 9pm.
 */
import { computed, onMounted, onUnmounted, ref, type ComputedRef } from 'vue'

/**
 * The greeting for a 24h hour. Pure and exported so the boundaries can be
 * tested without faking timers.
 *
 * Buckets: <5 night · <12 morning · <18 afternoon · <22 evening · else night.
 * Out-of-range/NaN input falls back to "Hello".
 */
export function greetingFor(hour: number): string {
  if (!Number.isFinite(hour) || hour < 0 || hour > 23) return 'Hello'
  if (hour < 5) return 'Good night'
  if (hour < 12) return 'Good morning'
  if (hour < 18) return 'Good afternoon'
  if (hour < 22) return 'Good evening'
  return 'Good night'
}

/** How often the greeting re-reads the clock (ms). */
const TICK_MS = 60_000

export function useGreeting(): {
  greeting: ComputedRef<string>
  todayLabel: ComputedRef<string>
} {
  // A plain revision counter is enough to invalidate both computeds; storing a
  // Date would allocate one per tick for no benefit.
  const now = ref(new Date())
  let timer: ReturnType<typeof setInterval> | null = null

  onMounted(() => {
    now.value = new Date()
    timer = setInterval(() => {
      now.value = new Date()
    }, TICK_MS)
  })

  onUnmounted(() => {
    if (timer !== null) {
      clearInterval(timer)
      timer = null
    }
  })

  const greeting = computed(() => greetingFor(now.value.getHours()))
  const todayLabel = computed(() =>
    now.value.toLocaleDateString(undefined, {
      weekday: 'long',
      month: 'long',
      day: 'numeric',
    }),
  )

  return { greeting, todayLabel }
}
