import { describe, it, expect, beforeEach } from 'vitest'
import { useHeaderContext, setCrumbs, type HeaderCrumb } from '../useHeaderContext'

/**
 * The crumb trail is module-singleton state shared by every caller (the header
 * reads it, pages write it, the router clears it), so these tests reset it in a
 * beforeEach rather than re-importing the module.
 */
beforeEach(() => {
  setCrumbs([])
})

describe('useHeaderContext', () => {
  it('starts empty', () => {
    const { crumbs } = useHeaderContext()
    expect(crumbs.value).toEqual([])
  })

  it('setCrumbs publishes the trail to every consumer', () => {
    const { crumbs } = useHeaderContext()
    const { setCrumbs: setFromPage } = useHeaderContext()

    const trail: HeaderCrumb[] = [
      { label: 'Organic chemistry', to: '/space/ada/organic-chemistry', icon: 'book' },
      { label: 'Week 3' },
    ]
    setFromPage(trail)

    expect(crumbs.value).toHaveLength(2)
    expect(crumbs.value[0]?.label).toBe('Organic chemistry')
    expect(crumbs.value[0]?.to).toBe('/space/ada/organic-chemistry')
    expect(crumbs.value[1]).toEqual({ label: 'Week 3' })
  })

  it('shares one singleton ref across useHeaderContext() calls', () => {
    expect(useHeaderContext().crumbs).toBe(useHeaderContext().crumbs)
  })

  it('copies the array so callers cannot mutate the published trail', () => {
    const { crumbs } = useHeaderContext()
    const source: HeaderCrumb[] = [{ label: 'Space' }]
    setCrumbs(source)

    source.push({ label: 'Sneaky' })

    expect(crumbs.value).toHaveLength(1)
  })

  it('setCrumbs([]) clears the trail (what router.afterEach does)', () => {
    const { crumbs } = useHeaderContext()
    setCrumbs([{ label: 'Chat' }])
    expect(crumbs.value).toHaveLength(1)

    setCrumbs([])
    expect(crumbs.value).toEqual([])
  })
})
