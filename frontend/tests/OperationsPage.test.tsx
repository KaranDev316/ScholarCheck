import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { OperationsPage } from '../src/pages/OperationsPage'

const rate = (count: number, total: number) => ({
  count,
  total,
  percent: total ? Math.round((1000 * count) / total) / 10 : null,
})

const OVERVIEW = {
  funnel: [
    { stage: 'Candidates discovered', count: 37 },
    { stage: 'Sources fetched', count: 30 },
    { stage: 'Proposals generated', count: 28 },
    { stage: 'Passed validation and published', count: 21 },
  ],
  catalogue: {
    published: 21, by_level: { PhD: 14 }, scheduled: rate(21, 21), rechecked: rate(20, 21), stale: 1,
    needs_attention: 1, overdue: 0,
  },
  extraction: {
    first_extraction: rate(9, 28), first_publication: rate(9, 28), publication_after_retry: rate(21, 28),
    validation_refused: rate(5, 28), fetch_failed: rate(0, 0), mean_seconds: 60,
  },
  failures: [],
  monitoring: { runs: 21, successful_runs: rate(20, 21), last_run_at: null, next_run_at: null },
  manual_interventions: 2,
  pending: { ready: 1, held: 0, waiting_for_model: 1, oldest_at: null },
  release: { open: false, why: 'no reliability evaluation is recorded', paused: false },
  health: { scheduler_running: true, scheduler_seen_at: null, model_status: 'not_configured', problems: ['No model key is set for the scheduler.'] },
}
const PENDING = {
  id: 'p1', opportunity_id: 'live-award', name: 'Live Award', provider: 'Example University', kind: 'change', status: 'ready',
  changes: [{ field: 'deadlines', before: ['Applications | 5 February 2027'], after: ['Applications | 12 March 2027'] }],
  changed_lines: ['+ Apply by 12 March 2027'], reasons: [], sources: ['https://example.org/award'], created_at: '2026-11-20T09:00:00Z',
}
const RECORD = {
  id: 'live-award', name: 'Live Award', provider: 'Example University', revision: 2, freshness: 'stale',
  last_run_at: '2026-11-20T10:00:00Z', last_success_at: '2026-11-15T10:00:00Z', next_run_at: '2026-11-20T14:00:00Z',
  last_outcome: 'failed', last_category: 'source_not_found', last_detail: 'The page answered 404.', failures: 3, stale: true,
}
const CANDIDATE = {
  id: 'held-award', name: 'Held Award', provider: 'Example Trust', official_url: 'https://example.org/award',
  state: 'on_hold', failure_category: 'unsupported_claim', failure_reason: 'The page does not say this.',
  attempts: 1, last_attempt_at: '2026-11-20T09:00:00Z', next_attempt_at: null,
}

function serve(overrides: Record<string, () => Response> = {}) {
  const fetcher = vi.fn(async (input: string, init?: RequestInit) => {
    const path = input.replace('/api/v1/operations', '')
    if (overrides[path]) return overrides[path]()
    if (new Headers(init?.headers).get('Authorization') !== 'Bearer good-token') {
      return Response.json({ message: 'Enter a valid operator token.' }, { status: 401 })
    }
    if (path === '/overview') return Response.json(OVERVIEW)
    if (path === '/records') return Response.json({ records: [RECORD] })
    if (path === '/pending') return Response.json({ pending: [PENDING] })
    if (path === '/candidates') return Response.json({ candidates: [CANDIDATE] })
    if (path === '/candidates/held-award') {
      return Response.json({
        attempts: [{
          number: 1, started_at: '2026-11-20T09:00:00Z', outcome: 'on_hold', category: 'unsupported_claim',
          reasons: ['The page does not say this.'], proposal: { opportunity: { id: 'held-award' } },
        }],
      })
    }
    return Response.json({ accepted: true }, { status: 202 })
  })
  vi.stubGlobal('fetch', fetcher)
  return fetcher
}

async function signIn(token = 'good-token') {
  await userEvent.type(screen.getByLabelText('Operator token'), token)
  await userEvent.click(screen.getByRole('button', { name: 'Open operations' }))
}

describe('operations page', () => {
  afterEach(() => sessionStorage.clear())

  it('asks for a token before requesting anything and explains a refusal', async () => {
    const fetcher = serve()
    render(<OperationsPage />)
    expect(fetcher).not.toHaveBeenCalled()
    await signIn('wrong')
    expect(await screen.findByRole('alert')).toHaveTextContent('Enter a valid operator token.')
    expect(sessionStorage).toHaveLength(0)
  })

  it('shows the funnel, rates with their counts, and problems with what to do', async () => {
    serve()
    render(<OperationsPage />)
    await signIn()
    const funnel = await screen.findByRole('region', { name: 'From candidate to catalogue' })
    expect(within(funnel).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      '37Candidates discovered', '30Sources fetched', '28Proposals generated',
      '21Passed validation and published', '20Published records rechecked',
    ])
    expect(screen.getByRole('row', { name: /first attempt 32.1% 9 of 28/i })).toBeInTheDocument()
    expect(screen.getByRole('row', { name: /failed fetches no data 0 of 0/i })).toBeInTheDocument()
    const record = screen.getByRole('row', { name: /live award/i })
    expect(record).toHaveTextContent('Page not found')
    expect(record).toHaveTextContent('Stale')
    expect(record).toHaveTextContent('3 failed in a row')
    expect(screen.getByRole('row', { name: /held award/i })).toHaveTextContent('Claim not supported')
  })

  it('shows why a waiting candidate cannot be read', async () => {
    const blocked = { ...CANDIDATE, state: 'queued', failure_category: null, failure_reason: 'The site answered 403.' }
    serve({ '/candidates': () => Response.json({ candidates: [blocked] }) })
    render(<OperationsPage />)
    await signIn()
    const row = await screen.findByRole('row', { name: /held award/i })
    expect(row).toHaveTextContent('Source check failed')
    expect(row).toHaveTextContent('The site answered 403.')
  })

  it('retries a held candidate and rechecks a record without publishing', async () => {
    const fetcher = serve()
    render(<OperationsPage />)
    await signIn()
    await userEvent.click(await screen.findByRole('button', { name: 'Retry Held Award' }))
    expect(await screen.findByText('Held Award is back in the queue.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Recheck Live Award' }))
    expect(await screen.findByText(/live award will be rechecked/i)).toBeInTheDocument()
    const posts = fetcher.mock.calls.filter(([, init]) => init?.method === 'POST').map(([url]) => url)
    expect(posts).toEqual([
      '/api/v1/operations/candidates/held-award/retry',
      '/api/v1/operations/records/live-award/recheck',
    ])
  })

  it('shows what would change and publishes only after the operator has compared it', async () => {
    const fetcher = serve()
    render(<OperationsPage />)
    await signIn()
    const waiting = await screen.findByRole('region', { name: 'In progress' })
    expect(screen.getByText(/Automatic publication:/)).toHaveTextContent('off, no reliability evaluation is recorded')
    expect(waiting).toHaveTextContent('5 February 2027')
    expect(waiting).toHaveTextContent('12 March 2027')
    expect(screen.getByRole('alert')).toHaveTextContent('No model key is set')
    const approve = within(waiting).getByRole('button', { name: 'Approve and publish Live Award' })
    expect(approve).toBeDisabled()
    await userEvent.click(within(waiting).getByRole('checkbox'))
    await userEvent.click(approve)
    expect(await screen.findByText('Live Award is published.')).toBeInTheDocument()
    expect(fetcher.mock.calls.map(([url]) => url)).toContain('/api/v1/operations/pending/p1/approve')
  })

  it('offers no approval for a held change and needs a reason to reject it', async () => {
    const held = { ...PENDING, status: 'held', reasons: ['The page does not say this.'] }
    const fetcher = serve({ '/pending': () => Response.json({ pending: [held] }) })
    render(<OperationsPage />)
    await signIn()
    const reject = await screen.findByRole('button', { name: 'Reject Live Award' })
    expect(screen.queryByRole('button', { name: /approve/i })).not.toBeInTheDocument()
    expect(reject).toBeDisabled()
    await userEvent.type(screen.getByLabelText('Reason for rejecting'), 'Another award')
    await userEvent.click(reject)
    expect(await screen.findByText('Rejected. Live Award is unchanged.')).toBeInTheDocument()
    const sent = fetcher.mock.calls.find(([url]) => url.endsWith('/reject'))?.[1]
    expect(sent?.body).toBe(JSON.stringify({ note: 'Another award' }))
  })

  it('reports a refused retry and a server fault', async () => {
    serve({
      '/candidates/held-award/retry': () => Response.json({ message: 'It is being processed.' }, { status: 409 }),
    })
    const view = render(<OperationsPage />)
    await signIn()
    await userEvent.click(await screen.findByRole('button', { name: 'Retry Held Award' }))
    expect(await screen.findByText('It is being processed.')).toBeInTheDocument()
    view.unmount()

    serve({ '/overview': () => Response.json({ message: 'Opportunity data is unavailable.' }, { status: 503 }) })
    render(<OperationsPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Opportunity data is unavailable.')
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })
})
