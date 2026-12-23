/**
 * The product has two public views: the unified landing/finder page (#home)
 * and individual scholarship detail pages (#cgsd-doctoral). #operations is the
 * operator view: it is not linked from the site and needs a token. Hash routes keep
 * links shareable without adding a router dependency.
 */
export type Route = { name: 'home' } | { name: 'operations' } | { name: 'scholarship'; id: string }

export function parseHash(hash: string): Route {
  const raw = hash.replace(/^#/, '')
  const [path] = raw.split('?')

  if (path === '' || path === 'home' || path === 'explore') {
    return { name: 'home' }
  }

  if (path === 'operations') {
    return { name: 'operations' }
  }

  return { name: 'scholarship', id: safeDecode(path) }
}

export function scholarshipHref(id: string): string {
  return `#${encodeURIComponent(id)}`
}

/** Changes whenever the visible page changes, so a view can remount cleanly. */
export function routeKey(route: Route): string {
  switch (route.name) {
    case 'home':
    case 'operations':
      return route.name
    case 'scholarship':
      return `scholarship|${route.id}`
  }
}

function safeDecode(value: string): string {
  try {
    return decodeURIComponent(value)
  } catch {
    return value
  }
}
