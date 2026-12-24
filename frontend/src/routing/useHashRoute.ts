import { useEffect, useLayoutEffect, useRef, useState } from 'react'

import { parseHash, type Route } from './routes'

/** Identifies one history entry; replaceHashParams keeps history.state. */
function entryKey(): string | null {
  const state: unknown = window.history.state
  if (typeof state !== 'object' || state === null || !('entry' in state)) return null
  return typeof state.entry === 'string' ? state.entry : null
}

function markEntry(): string {
  const key = `${Date.now()}-${Math.random()}`
  window.history.replaceState({ entry: key }, '')
  return key
}

/**
 * Follows the URL hash. The browser fires `hashchange` on in-page link clicks,
 * so navigation works with plain anchors and links stay copyable.
 *
 * A link opens its page at the top. Back and Forward return to where the
 * visitor was, so a long result list does not have to be scrolled again.
 */
export function useHashRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash))
  const scrollTarget = useRef<number | null>(null)

  useEffect(() => {
    const positions = new Map<string, number>()
    let current = entryKey() ?? markEntry()

    function handleScroll() {
      positions.set(current, window.scrollY)
    }

    function handleHashChange() {
      const known = entryKey()
      current = known ?? markEntry()
      scrollTarget.current = (known && positions.get(known)) || 0
      setRoute(parseHash(window.location.hash))
    }

    window.addEventListener('scroll', handleScroll, { passive: true })
    window.addEventListener('hashchange', handleHashChange)
    return () => {
      window.removeEventListener('scroll', handleScroll)
      window.removeEventListener('hashchange', handleHashChange)
    }
  }, [])

  // After the new view is in the page, so it is tall enough to scroll.
  useLayoutEffect(() => {
    if (scrollTarget.current === null) return
    window.scrollTo(0, scrollTarget.current)
    scrollTarget.current = null
  }, [route])

  return route
}
