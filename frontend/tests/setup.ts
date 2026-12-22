import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'

// jsdom has no layout, and its window.scrollTo only logs "not implemented".
// Route changes call it, so replace it with a no-op rather than noise.
window.scrollTo = () => {}

// Deadline logic compares published dates with today. Pin the clock so the
// fixtures' dates keep the same open/passed meaning whenever the suite runs.
// Only Date is faked: timers, promises and user-event keep real behaviour.
export const TEST_NOW = new Date('2026-11-20T12:00:00Z')
beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: TEST_NOW })
})
afterEach(() => {
  vi.useRealTimers()
})

// Without `test.globals`, Testing Library cannot register its own cleanup.
afterEach(() => {
  cleanup()
  // Views keep filter and tab state in the URL; start every test from a clean one.
  window.history.replaceState(null, '', '/')
  document.title = ''
})

vi.stubEnv('VITE_PREVIEW_DATA', 'true')
