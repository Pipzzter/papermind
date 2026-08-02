/**
 * useHeaderContext — the page -> shell breadcrumb channel (v4 ORCHESTRATOR C2).
 *
 * There is exactly ONE `<AppHeader>` in the app (mounted by DefaultLayout). A
 * page that wants context next to the brand ("Space · Folder", a chat's active
 * space, …) publishes it here instead of mounting a header of its own:
 *
 *   const { setCrumbs } = useHeaderContext()
 *   watchEffect(() => setCrumbs([{ label: space.name, to: `/space/${o}/${s}`, icon: 'book' }]))
 *
 * The crumbs are module-singleton state (the header is a singleton too) and are
 * cleared automatically by `router.afterEach` on every navigation, so a page
 * never has to clean up after itself on unmount.
 */
import { ref, type Ref } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

export interface HeaderCrumb {
  /** Visible text. Truncates in the header when the viewport is narrow. */
  label: string
  /** Optional target — a crumb without `to` renders as plain text. */
  to?: RouteLocationRaw
  /** Optional `AppIcon` name rendered before the label. */
  icon?: string
}

/** Singleton crumb trail rendered by AppHeader beside the BrandMark. */
const crumbs = ref<HeaderCrumb[]>([])

/**
 * Replace the crumb trail. Pass `[]` to clear (what the router does on every
 * navigation). Always assigns a fresh array so callers can't mutate our state.
 */
export function setCrumbs(next: HeaderCrumb[]): void {
  crumbs.value = [...next]
}

export function useHeaderContext(): {
  crumbs: Ref<HeaderCrumb[]>
  setCrumbs: (next: HeaderCrumb[]) => void
} {
  return { crumbs, setCrumbs }
}
