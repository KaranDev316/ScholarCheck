/**
 * Page state that belongs in a shareable link (finder filters, the active
 * detail tab) lives in the query part of the hash: `#home?q=phd&level=PhD`.
 *
 * Updates use `history.replaceState`, which never fires `hashchange`, so the
 * route does not change and the view keeps its focus and scroll position. The
 * updated URL is what Back returns to after visiting a scholarship.
 */
export function readHashParams(hash: string = window.location.hash): URLSearchParams {
  const index = hash.indexOf('?')
  return new URLSearchParams(index === -1 ? '' : hash.slice(index + 1))
}

export function hashWithParams(hash: string, params: URLSearchParams): string {
  const raw = hash.replace(/^#/, '')
  const path = raw.split('?')[0]
  const query = params.toString()
  return `#${path}${query ? `?${query}` : ''}`
}

export function replaceHashParams(params: URLSearchParams): void {
  // Nothing to record and nothing recorded: leave a bare or empty hash alone.
  if (!params.toString() && !window.location.hash.includes('?')) return
  const next = hashWithParams(window.location.hash || '#home', params)
  if (next === window.location.hash) return
  const url = `${window.location.pathname}${window.location.search}${next}`
  window.history.replaceState(window.history.state, '', url)
}
