/**
 * Small date/time helpers for the Space page (Session 4).
 *
 * Kept local to `components/space/` (no shared util existed pre-v3; each surface
 * rolled its own formatting). Session 6 may hoist these into a shared util if
 * other surfaces need them.
 */

/**
 * A compact "time ago" label (e.g. "just now", "5m ago", "3h ago", "2d ago").
 * Falls back to an absolute short date for anything older than ~4 weeks. Returns
 * '' for a null/empty/unparseable input so callers can `v-if` on it.
 */
export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  const t = d.getTime()
  if (Number.isNaN(t)) return ''
  const sec = Math.round((Date.now() - t) / 1000)
  if (sec < 45) return 'just now'
  const min = Math.round(sec / 60)
  if (min < 60) return `${min}m ago`
  const hr = Math.round(min / 60)
  if (hr < 24) return `${hr}h ago`
  const day = Math.round(hr / 24)
  if (day < 7) return `${day}d ago`
  const wk = Math.round(day / 7)
  if (wk < 5) return `${wk}w ago`
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

/** A human absolute date, e.g. "Jul 9, 2026". Empty string when unparseable. */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
}
