import { useEffect } from 'react'

export const SITE_TITLE = 'ScholarCheck — Find funding. Check the evidence.'

/** Gives each view its own tab and history title; a blank page title means the site title. */
export function useDocumentTitle(pageTitle: string | null): void {
  useEffect(() => {
    document.title = pageTitle ? `${pageTitle} · ScholarCheck` : SITE_TITLE
  }, [pageTitle])
}
