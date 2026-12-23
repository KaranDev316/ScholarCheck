/** Operator API client. Every answer comes from stored pipeline data. */

export interface Rate {
  count: number
  total: number
  percent: number | null
}

export interface Overview {
  funnel: { stage: string; count: number }[]
  catalogue: {
    published: number
    by_level: Record<string, number>
    scheduled: Rate
    rechecked: Rate
    stale: number
    needs_attention: number
    overdue: number
  }
  extraction: {
    first_extraction: Rate
    first_publication: Rate
    publication_after_retry: Rate
    validation_refused: Rate
    fetch_failed: Rate
    mean_seconds: number | null
  }
  failures: { category: string; attempts: number }[]
  monitoring: {
    runs: number
    successful_runs: Rate
    last_run_at: string | null
    next_run_at: string | null
  }
  manual_interventions: number
  pending: { ready: number; held: number; waiting_for_model: number; oldest_at: string | null }
  release: { open: boolean; why: string; paused: boolean }
  health: { scheduler_running: boolean; scheduler_seen_at: string | null; model_status: string; problems: string[] }
}

export interface PendingRevision {
  id: string
  opportunity_id: string
  name: string | null
  provider: string | null
  kind: 'new' | 'change'
  status: 'ready' | 'held' | 'detected'
  changes: { field: string; before: string[]; after: string[] }[]
  changed_lines: string[]
  reasons: string[]
  sources: string[]
  created_at: string
}

export interface MonitoredRecord {
  id: string
  name: string
  provider: string
  revision: number
  freshness: 'current' | 'needs_recheck' | 'stale' | 'not_checked'
  last_run_at: string | null
  last_success_at: string | null
  next_run_at: string | null
  last_outcome: string | null
  last_category: string | null
  last_detail: string | null
  failures: number
  stale: boolean
}

export interface QueuedCandidate {
  id: string
  name: string
  provider: string
  official_url: string
  state: string
  failure_category: string | null
  failure_reason: string | null
  attempts: number
  last_attempt_at: string | null
  next_attempt_at: string | null
}

export interface HistoryEntry {
  key: string
  at: string
  outcome: string
  category: string | null
  reasons: string[]
  proposal: unknown
}

export class OperatorError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function call<T>(token: string, path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api/v1/operations${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${token}`, ...(init.body ? { 'Content-Type': 'application/json' } : {}) },
  })
  const body: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const message =
      body && typeof body === 'object' && 'message' in body ? String(body.message) : 'The request failed.'
    throw new OperatorError(response.status, message)
  }
  return body as T
}

export interface OperationsData {
  overview: Overview
  records: MonitoredRecord[]
  candidates: QueuedCandidate[]
  pending: PendingRevision[]
}

export async function loadOperations(token: string, signal?: AbortSignal): Promise<OperationsData> {
  const [overview, records, candidates, pending] = await Promise.all([
    call<Overview>(token, '/overview', { signal }),
    call<{ records: MonitoredRecord[] }>(token, '/records', { signal }),
    call<{ candidates: QueuedCandidate[] }>(token, '/candidates', { signal }),
    call<{ pending: PendingRevision[] }>(token, '/pending', { signal }),
  ])
  return { overview, records: records.records, candidates: candidates.candidates, pending: pending.pending }
}

export async function loadHistory(
  token: string,
  kind: 'records' | 'candidates',
  id: string,
): Promise<HistoryEntry[]> {
  const path = `/${kind}/${encodeURIComponent(id)}`
  if (kind === 'records') {
    const body = await call<{
      runs: (Omit<HistoryEntry, 'key' | 'at'> & { id: string; attempted_at: string; detail: string })[]
    }>(token, path)
    return body.runs.map((run) => ({
      ...run,
      key: run.id,
      at: run.attempted_at,
      reasons: run.reasons.length ? run.reasons : [run.detail],
    }))
  }
  const body = await call<{
    attempts: (Omit<HistoryEntry, 'key' | 'at'> & { number: number; started_at: string })[]
  }>(token, path)
  return body.attempts.map((attempt) => ({
    ...attempt,
    key: String(attempt.number),
    at: attempt.started_at,
  }))
}

export async function requestAttempt(
  token: string,
  kind: 'records' | 'candidates',
  id: string,
): Promise<void> {
  const action = kind === 'records' ? 'recheck' : 'retry'
  await call(token, `/${kind}/${encodeURIComponent(id)}/${action}`, { method: 'POST' })
}

export async function approvePending(token: string, id: string): Promise<void> {
  await call(token, `/pending/${encodeURIComponent(id)}/approve`, { method: 'POST' })
}

export async function rejectPending(token: string, id: string, note: string): Promise<void> {
  await call(token, `/pending/${encodeURIComponent(id)}/reject`, { method: 'POST', body: JSON.stringify({ note }) })
}
