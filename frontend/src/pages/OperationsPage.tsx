import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from 'react'

import { PendingRevisions } from '../components/PendingRevisions'
import {
  approvePending,
  loadHistory,
  loadOperations,
  OperatorError,
  rejectPending,
  requestAttempt,
  type HistoryEntry,
  type MonitoredRecord,
  type OperationsData,
  type QueuedCandidate,
  type Rate,
} from '../api/operations'
import '../styles/operations.css'

const TOKEN_KEY = 'scholarcheck.operator'

/** What went wrong and what to do about it, in the operator's words. */
const CATEGORIES: Record<string, { label: string; action: string }> = {
  source_not_found: { label: 'Page not found', action: 'Find the new official address, or confirm the award has ended.' },
  source_blocked: { label: 'Site refused us', action: 'Use another official page. Do not work around the refusal.' },
  source_refused: { label: 'Not allowed to fetch', action: 'The site’s access rules forbid this address. Use another official page.' },
  source_unavailable: { label: 'Site unreachable', action: 'Retried automatically. Check the address if it continues.' },
  source_rate_limited: { label: 'Site asked us to slow down', action: 'Retried automatically later.' },
  source_unreadable: { label: 'No readable text', action: 'The page may need a browser to load. Use another official page.' },
  model_unavailable: { label: 'Model service down', action: 'Retried automatically.' },
  model_quota: { label: 'Model credit used up', action: 'Add credit to the model account, then retry.' },
  model_not_configured: { label: 'Model not configured', action: 'Set the models and a valid API key for the worker, then retry.' },
  extraction: { label: 'Extraction failed', action: 'Read the reasons, then retry.' },
  unsupported_claim: { label: 'Claim not supported', action: 'Compare the proposal with the source, then retry.' },
  omission: { label: 'Something left out', action: 'The source states more than the proposal. Retry.' },
  conflicting_source: { label: 'Source conflicts', action: 'Official pages disagree. Wait for the provider to correct them.' },
  review_finding: { label: 'Open review finding', action: 'Resolve the recorded finding first.' },
  gate_rule: { label: 'Publication rule', action: 'Read the reasons, then retry.' },
  unresolved_change: { label: 'Change not resolved', action: 'Read again within a week, or as soon as the page changes.' },
  ready: { label: 'Verified', action: 'Published automatically when the release opens.' },
  incomplete_source: { label: 'Page says too little', action: 'Linked official pages were read too. Tried again later.' },
  assurance: { label: 'Second check found a mistake', action: 'Read again automatically.' },
  second_reading: { label: 'Two readings differ', action: 'Read again automatically.' },
  out_of_scope: { label: 'Not a degree award', action: 'Left out of the catalogue.' },
  change_rejected: { label: 'Change rejected', action: 'Read again when the page changes. Recheck to reconsider now.' },
  operator_rejected: { label: 'Rejected by an operator', action: 'Retry to extract it again.' },
  rules_changed: { label: 'Needs full recheck', action: 'Checked under older rules. Recheck when the models are available.' },
  internal: { label: 'Internal fault', action: 'See the worker log.' },
}

const OUTCOMES: Record<string, { label: string; tone: string }> = {
  unchanged: { label: 'No change', tone: 'stated' },
  immaterial: { label: 'Minor page change', tone: 'stated' },
  published: { label: 'Published', tone: 'stated' },
  ready: { label: 'Verified', tone: 'deadline-closing-soon' },
  held: { label: 'On hold', tone: 'deadline-closing-soon' },
  on_hold: { label: 'On hold', tone: 'deadline-closing-soon' },
  failed: { label: 'Failed', tone: 'conflict' },
}

const IN_PROGRESS: Record<string, string> = {
  discovered: 'Discovered',
  queued: 'Queued',
  fetched: 'Fetched',
  extracted: 'Extracted',
  validating: 'Being checked',
}

function when(value: string | null): string {
  if (!value) return 'Never'
  return new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
}

function percent(rate: Rate): string {
  return rate.percent === null ? 'No data' : `${rate.percent}%`
}

function OutcomeChip({ outcome }: { outcome: string | null }) {
  if (!outcome) return <span className="chip neutral">Not run yet</span>
  const known = OUTCOMES[outcome]
  return (
    <span className={`chip ${known?.tone ?? 'neutral'}`}>
      {known?.label ?? IN_PROGRESS[outcome] ?? outcome}
    </span>
  )
}

function Problem({ category, detail }: { category: string | null; detail: string | null }) {
  if (!category && !detail) return <span className="muted small">None</span>
  const known = category ? CATEGORIES[category] : undefined
  return (
    <div className="ops-problem">
      <strong>{known?.label ?? category ?? 'Source check failed'}</strong>
      {known && <p className="small">{known.action}</p>}
      {detail && <p className="small muted ops-reason">{detail}</p>}
    </div>
  )
}

function Measure({ label, rate }: { label: string; rate: Rate }) {
  return (
    <tr>
      <th scope="row">{label}</th>
      <td className="ops-number">{percent(rate)}</td>
      <td className="ops-number muted">
        {rate.count} of {rate.total}
      </td>
    </tr>
  )
}

interface HistoryProps {
  token: string
  kind: 'records' | 'candidates'
  id: string
}

function History({ token, kind, id }: HistoryProps) {
  const [entries, setEntries] = useState<HistoryEntry[] | null>(null)
  const [error, setError] = useState('')

  function open(isOpen: boolean) {
    if (!isOpen) return
    setError('')
    loadHistory(token, kind, id)
      .then(setEntries)
      .catch((err: unknown) => setError(err instanceof Error ? err.message : 'Could not load the history.'))
  }

  return (
    <details className="ops-history" onToggle={(event) => open(event.currentTarget.open)}>
      <summary>History and proposals</summary>
      {error && <p role="alert">{error}</p>}
      {!entries && !error && <p className="small muted">Loading…</p>}
      {entries?.length === 0 && <p className="small muted">No attempts yet.</p>}
      <ol>
        {entries?.map((entry) => (
          <li key={entry.key}>
            <p>
              <OutcomeChip outcome={entry.outcome} /> <span className="small muted">{when(entry.at)}</span>
            </p>
            {entry.reasons.length > 0 && (
              <ul className="small">
                {entry.reasons.map((reason, index) => (
                  <li key={index}>{reason}</li>
                ))}
              </ul>
            )}
            {entry.proposal != null && (
              <details>
                <summary>Proposal that was not published</summary>
                <pre tabIndex={0}>{JSON.stringify(entry.proposal, null, 2)}</pre>
              </details>
            )}
          </li>
        ))}
      </ol>
    </details>
  )
}

interface RowActions {
  token: string
  busy: string | null
  onRequest: (kind: 'records' | 'candidates', id: string, name: string) => void
}

function CandidateRow({ item, token, busy, onRequest }: { item: QueuedCandidate } & RowActions) {
  const waiting = item.state === 'failed' || item.state === 'on_hold'
  return (
    <tr>
      <th scope="row">
        <a href={item.official_url} target="_blank" rel="noreferrer">
          {item.name}
        </a>
        <span className="small muted">{item.provider}</span>
        <History token={token} kind="candidates" id={item.id} />
      </th>
      <td>
        <OutcomeChip outcome={item.state} />
      </td>
      <td>
        <Problem category={item.failure_category} detail={item.failure_reason} />
      </td>
      <td className="small">
        {item.attempts} {item.attempts === 1 ? 'attempt' : 'attempts'}
        <br />
        Last: {when(item.last_attempt_at)}
        {item.next_attempt_at && (
          <>
            <br />
            Next: {when(item.next_attempt_at)}
          </>
        )}
      </td>
      <td>
        {waiting && (
          <button
            className="btn sm alt"
            type="button"
            disabled={busy === item.id}
            aria-label={`Retry ${item.name}`}
            onClick={() => onRequest('candidates', item.id, item.name)}
          >
            Retry
          </button>
        )}
      </td>
    </tr>
  )
}

function RecordRow({ item, token, busy, onRequest }: { item: MonitoredRecord } & RowActions) {
  return (
    <tr>
      <th scope="row">
        <a href={`#${encodeURIComponent(item.id)}`}>{item.name}</a>
        <span className="small muted">
          {item.provider}, revision {item.revision}
        </span>
        <History token={token} kind="records" id={item.id} />
      </th>
      <td>
        <OutcomeChip outcome={item.last_outcome} />
        {item.stale && <span className="chip conflict">Stale</span>}
      </td>
      <td>
        <Problem category={item.last_category} detail={item.last_detail} />
      </td>
      <td className="small">
        Last success: {when(item.last_success_at)}
        <br />
        Last run: {when(item.last_run_at)}
        <br />
        Next: {when(item.next_run_at)}
        {item.failures > 0 && (
          <>
            <br />
            {item.failures} failed in a row
          </>
        )}
      </td>
      <td>
        <button
          className="btn sm alt"
          type="button"
          disabled={busy === item.id}
          aria-label={`Recheck ${item.name}`}
          onClick={() => onRequest('records', item.id, item.name)}
        >
          Recheck
        </button>
      </td>
    </tr>
  )
}

function Table({ caption, headings, children }: { caption: string; headings: string[]; children: ReactNode }) {
  return (
    <div className="ops-scroll">
      <table className="ops-table">
        <caption>{caption}</caption>
        <thead>
          <tr>
            {headings.map((heading) => (
              <th key={heading} scope="col">
                {heading}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}

function SignIn({ message, onSubmit }: { message: string; onSubmit: (token: string) => void }) {
  const [value, setValue] = useState('')
  function submit(event: FormEvent) {
    event.preventDefault()
    if (value.trim()) onSubmit(value.trim())
  }
  return (
    <form className="card ops-signin" onSubmit={submit}>
      <label htmlFor="operator-token">Operator token</label>
      <input
        id="operator-token"
        type="password"
        autoComplete="off"
        value={value}
        onChange={(event) => setValue(event.target.value)}
        aria-describedby="operator-token-help"
        aria-invalid={message ? true : undefined}
      />
      <p id="operator-token-help" className="small muted">
        Kept in this tab only and forgotten when you close it.
      </p>
      {message && <p role="alert">{message}</p>}
      <button className="btn btn-primary" type="submit">
        Open operations
      </button>
    </form>
  )
}

export function OperationsPage() {
  const [token, setToken] = useState(() => sessionStorage.getItem(TOKEN_KEY) ?? '')
  const [data, setData] = useState<OperationsData | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [reload, setReload] = useState(0)

  const signOut = useCallback((message = '') => {
    sessionStorage.removeItem(TOKEN_KEY)
    setToken('')
    setData(null)
    setError(message)
  }, [])

  useEffect(() => {
    if (!token) return
    const controller = new AbortController()
    loadOperations(token, controller.signal)
      .then((loaded) => {
        sessionStorage.setItem(TOKEN_KEY, token)
        setData(loaded)
        setError('')
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return
        const message = err instanceof Error ? err.message : 'Could not load operations.'
        if (err instanceof OperatorError && [401, 404, 429].includes(err.status)) signOut(message)
        else setError(message)
      })
    return () => controller.abort()
  }, [token, reload, signOut])

  function request(kind: 'records' | 'candidates', id: string, name: string) {
    setBusy(id)
    setNotice('')
    requestAttempt(token, kind, id)
      .then(() => {
        setNotice(
          kind === 'records'
            ? `${name} will be rechecked on the next worker run.`
            : `${name} is back in the queue.`,
        )
        setReload((count) => count + 1)
      })
      .catch((err: unknown) => setNotice(err instanceof Error ? err.message : 'The request failed.'))
      .finally(() => setBusy(null))
  }

  function decide(id: string, decision: Promise<void>, done: string) {
    setBusy(id)
    setNotice('')
    decision
      .then(() => {
        setNotice(done)
        setReload((count) => count + 1)
      })
      .catch((err: unknown) => setNotice(err instanceof Error ? err.message : 'The request failed.'))
      .finally(() => setBusy(null))
  }

  const rows = { token, busy, onRequest: request }
  const unfinished = data?.candidates.filter((item) => item.state !== 'published') ?? []

  return (
    <div className="container wrap ops">
      <div className="ops-head">
        <div>
          <h1>Operations</h1>
          <p className="muted">
            What the pipeline did, what it could not do, and why. Verified records are published
            automatically; nothing here waits for you.
          </p>
        </div>
        {data && (
          <div className="ops-buttons">
            <button className="btn sm alt" type="button" onClick={() => setReload((count) => count + 1)}>
              Refresh
            </button>
            <button className="btn sm alt" type="button" onClick={() => signOut()}>
              Sign out
            </button>
          </div>
        )}
      </div>

      {!token && <SignIn message={error} onSubmit={setToken} />}
      {token && !data && !error && <p role="status">Loading operations…</p>}
      {token && error && (
        <div className="state-error" role="alert">
          <p>{error}</p>
          <button className="btn btn-primary" type="button" onClick={() => setReload((count) => count + 1)}>
            Try again
          </button>
        </div>
      )}
      <p role="status" className="ops-notice">
        {notice}
      </p>

      {data && (
        <>
          <p className="muted">
            Automatic publication:{' '}
            {data.overview.release.paused ? 'paused' : data.overview.release.open ? 'on' : `off, ${data.overview.release.why}`}.
          </p>
          {data.overview.health.problems.length > 0 && (
            <div className="ops-health" role="alert">
              <strong>Monitoring needs attention</strong>
              <ul>
                {data.overview.health.problems.map((problem) => (
                  <li key={problem}>{problem}</li>
                ))}
              </ul>
            </div>
          )}

          <section aria-labelledby="ops-pending">
            <h2 id="ops-pending">In progress</h2>
            <PendingRevisions
              items={data.pending}
              busy={busy}
              onApprove={(item) => decide(item.id, approvePending(token, item.id), `${item.name} is published.`)}
              onReject={(item, note) =>
                decide(item.id, rejectPending(token, item.id, note), `Rejected. ${item.name} is unchanged.`)
              }
            />
          </section>

          <section aria-labelledby="ops-funnel">
            <h2 id="ops-funnel">From candidate to catalogue</h2>
            <ol className="ops-funnel">
              {[
                ...data.overview.funnel,
                { stage: 'Published records rechecked', count: data.overview.catalogue.rechecked.count },
              ].map((step) => (
                <li key={step.stage}>
                  <span className="ops-count">{step.count}</span>
                  <span>{step.stage}</span>
                </li>
              ))}
            </ol>
            <p className="small muted">
              {data.overview.catalogue.published} records are public
              {Object.entries(data.overview.catalogue.by_level).map(([level, count]) => `, ${count} ${level}`)}. A record
              can cover more than one level.
            </p>
          </section>

          <section aria-labelledby="ops-measures">
            <h2 id="ops-measures">Measures</h2>
            <Table caption="Rates with the counts behind them" headings={['Measure', 'Rate', 'Count']}>
              <Measure label="Passed the evidence checks on the first attempt" rate={data.overview.extraction.first_publication} />
              <Measure label="Passed after automatic retry" rate={data.overview.extraction.publication_after_retry} />
              <Measure label="Refused by evidence checks" rate={data.overview.extraction.validation_refused} />
              <Measure label="Failed fetches" rate={data.overview.extraction.fetch_failed} />
              <Measure label="On the monitoring schedule" rate={data.overview.catalogue.scheduled} />
              <Measure label="Rechecked successfully at least once" rate={data.overview.catalogue.rechecked} />
              <Measure label="Successful monitoring runs" rate={data.overview.monitoring.successful_runs} />
              <tr>
                <th scope="row">Stale records</th>
                <td className="ops-number">{data.overview.catalogue.stale}</td>
                <td className="ops-number muted">of {data.overview.catalogue.published}</td>
              </tr>
              <tr>
                <th scope="row">Manual interventions</th>
                <td className="ops-number">{data.overview.manual_interventions}</td>
                <td />
              </tr>
            </Table>
            <p className="small muted">
              Last monitoring run: {when(data.overview.monitoring.last_run_at)}. Next due:{' '}
              {when(data.overview.monitoring.next_run_at)}.
            </p>
          </section>

          <section aria-labelledby="ops-records">
            <h2 id="ops-records">Published records</h2>
            {data.records.length === 0 ? (
              <p>No records are published yet.</p>
            ) : (
              <Table
                caption="Records needing attention come first"
                headings={['Scholarship', 'Last check', 'Problem', 'Schedule', 'Action']}
              >
                {data.records.map((item) => (
                  <RecordRow key={item.id} item={item} {...rows} />
                ))}
              </Table>
            )}
          </section>

          <section aria-labelledby="ops-candidates">
            <h2 id="ops-candidates">Candidates not published</h2>
            {unfinished.length === 0 ? (
              <p>Every candidate has been published.</p>
            ) : (
              <Table
                caption="Failed and held candidates come first"
                headings={['Scholarship', 'State', 'Problem', 'Attempts', 'Action']}
              >
                {unfinished.map((item) => (
                  <CandidateRow key={item.id} item={item} {...rows} />
                ))}
              </Table>
            )}
          </section>
        </>
      )}
    </div>
  )
}
