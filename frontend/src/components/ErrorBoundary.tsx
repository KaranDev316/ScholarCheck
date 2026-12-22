import { Component, type ErrorInfo, type ReactNode } from 'react'

interface ErrorBoundaryProps {
  children: ReactNode
}

interface ErrorBoundaryState {
  failed: boolean
}

/**
 * A rendering error in one view shows a plain recovery message while the
 * header and footer stay usable. App keys this boundary by route, so moving
 * to another page clears the error.
 */
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { failed: false }

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { failed: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('ScholarCheck view failed to render', error, info.componentStack)
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div className="container wrap">
        <div className="state-error" role="alert">
          <h1 className="h-section">Something went wrong showing this page</h1>
          <p className="muted">Reload the page, or go back to the list of scholarships.</p>
          <div className="error-actions">
            <button className="btn btn-primary" type="button" onClick={() => window.location.reload()}>
              Reload page
            </button>
            <a className="btn btn-secondary" href="#home">
              Back to scholarships
            </a>
          </div>
        </div>
      </div>
    )
  }
}
