import { lazy, Suspense, useEffect, useRef, useState } from 'react'

import { ErrorBoundary } from './components/ErrorBoundary'
import { SiteFooter } from './components/SiteFooter'
import { SiteHeader, type HeaderSection } from './components/SiteHeader'
import { findScholarship, getCatalogue, loadCatalogue } from './data/catalogue'
import { HomePage } from './pages/HomePage'
import { NotFoundPage } from './pages/NotFoundPage'
import { ScholarshipPage } from './pages/ScholarshipPage'
import { routeKey } from './routing/routes'
import { useHashRoute } from './routing/useHashRoute'

const preview = getCatalogue()

// Visitors never download the operator view.
const OperationsPage = lazy(() =>
  import('./pages/OperationsPage').then((page) => ({ default: page.OperationsPage })),
)

function App() {
  const route = useHashRoute()
  const [catalogue, setCatalogue] = useState(preview)
  const [loading, setLoading] = useState(!preview.isDevelopment)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    if (preview.isDevelopment) return
    const controller = new AbortController()
    loadCatalogue(controller.signal)
      .then(setCatalogue)
      .catch((err: unknown) => {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : 'Could not load scholarships.')
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [attempt])
  const mainRef = useRef<HTMLElement>(null)
  const firstRender = useRef(true)
  const current = routeKey(route)

  // Moving focus to the new view lets screen readers announce the change.
  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false
      return
    }
    // preventScroll keeps the page at the top, with the site header in view.
    mainRef.current?.focus({ preventScroll: true })
  }, [current])

  let view
  let section: HeaderSection = 'scholarship'

  switch (route.name) {
    case 'home':
      section = 'home'
      view = <HomePage records={catalogue.records} isDevelopment={catalogue.isDevelopment} />
      break
    case 'operations':
      view = (
        <Suspense fallback={<p className="container wrap">Loading…</p>}>
          <OperationsPage />
        </Suspense>
      )
      break
    case 'scholarship': {
      const record = findScholarship(catalogue.records, route.id)
      view = record ? (
        <ScholarshipPage record={record} isDevelopment={catalogue.isDevelopment} />
      ) : (
        <NotFoundPage id={route.id} />
      )
      break
    }
  }

  return (
    <>
      <button className="skip" type="button" onClick={() => mainRef.current?.focus()}>
        Skip to content
      </button>
      <SiteHeader current={section} />
      <main id="main" ref={mainRef} tabIndex={-1}>
        {route.name === 'operations' ? (
          <ErrorBoundary key={current}>{view}</ErrorBoundary>
        ) : loading ? (
          <div className="container wrap loading-state" role="status">
            <p className="small muted">Loading scholarships…</p>
            <div className="card-grid" aria-hidden="true">
              <div className="skeleton" />
              <div className="skeleton" />
              <div className="skeleton" />
            </div>
          </div>
        ) : error ? (
          <div className="container wrap">
            <div className="state-error" role="alert">
              <p>{error}</p>
              <button
                className="btn btn-primary"
                type="button"
                onClick={() => {
                  setLoading(true)
                  setError('')
                  setAttempt(attempt + 1)
                }}
              >
                Try again
              </button>
            </div>
          </div>
        ) : (
          <ErrorBoundary key={current}>{view}</ErrorBoundary>
        )}
      </main>
      <SiteFooter />
    </>
  )
}

export default App
