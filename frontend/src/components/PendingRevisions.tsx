import { useState, type FormEvent } from 'react'

import type { PendingRevision } from '../api/operations'
import { displayUrl, formatDate } from '../data/format'

const HEADINGS: Record<PendingRevision['status'], { title: string; help: string }> = {
  ready: {
    title: 'Verified, published automatically when the release opens',
    help: 'Nothing is needed from you. You may compare it with the official page and publish or reject it now.',
  },
  held: {
    title: 'Held by the checks',
    help: 'The page does not support it yet. It is read again automatically; what is published stays.',
  },
  detected: {
    title: 'Page changed, not read yet',
    help: 'The change is saved. It is read when the model service is available.',
  },
}

interface Props {
  items: PendingRevision[]
  busy: string | null
  onApprove: (item: PendingRevision) => void
  onReject: (item: PendingRevision, note: string) => void
}

function Lines({ title, lines }: { title: string; lines: string[] }) {
  if (lines.length === 0) return null
  return (
    <div>
      <p className="small muted">{title}</p>
      <ul>
        {lines.map((line, index) => (
          <li key={index}>{line}</li>
        ))}
      </ul>
    </div>
  )
}

function PendingItem({ item, busy, onApprove, onReject }: Omit<Props, 'items'> & { item: PendingRevision }) {
  const [compared, setCompared] = useState(false)
  const [note, setNote] = useState('')
  const name = item.name ?? item.opportunity_id
  const waiting = busy === item.id

  function reject(event: FormEvent) {
    event.preventDefault()
    if (note.trim()) onReject(item, note.trim())
  }

  return (
    <li className="ops-pending">
      <h4>{name}</h4>
      <p className="small muted">
        {item.kind === 'new' ? 'New scholarship' : 'Change to a published record'}, {item.provider}, waiting since{' '}
        {formatDate(item.created_at)}
      </p>
      <p className="small">
        Official page:{' '}
        {item.sources.map((url) => (
          <a key={url} href={url} target="_blank" rel="noreferrer">
            {displayUrl(url)}{' '}
          </a>
        ))}
      </p>
      {item.changes.map((change) => (
        <section key={change.field} className="ops-change">
          <h5>{change.field}</h5>
          <Lines title="Published now" lines={change.before} />
          <Lines title={item.kind === 'new' ? 'Proposed' : 'Would become'} lines={change.after} />
        </section>
      ))}
      <Lines title="Why it is held" lines={item.reasons} />
      {item.changed_lines.length > 0 && (
        <details className="ops-history">
          <summary>Lines that changed on the page</summary>
          <ul>
            {item.changed_lines.map((line, index) => (
              <li key={index}>
                {line.startsWith('+') ? 'Added: ' : 'Removed: '}
                {line.slice(2)}
              </li>
            ))}
          </ul>
        </details>
      )}
      {item.status === 'ready' && (
        <div className="ops-decide">
          <label>
            <input type="checkbox" checked={compared} onChange={(event) => setCompared(event.target.checked)} /> I compared
            every line with the official page
          </label>
          <button
            className="btn btn-primary"
            type="button"
            disabled={!compared || waiting}
            aria-label={`Approve and publish ${name}`}
            onClick={() => onApprove(item)}
          >
            Approve and publish
          </button>
        </div>
      )}
      <form className="ops-decide" onSubmit={reject}>
        <label htmlFor={`reject-${item.id}`}>Reason for rejecting</label>
        <input id={`reject-${item.id}`} value={note} maxLength={1000} onChange={(event) => setNote(event.target.value)} />
        <button className="btn sm alt" type="submit" disabled={!note.trim() || waiting} aria-label={`Reject ${name}`}>
          Reject
        </button>
      </form>
    </li>
  )
}

export function PendingRevisions({ items, ...actions }: Props) {
  if (items.length === 0) return <p>Nothing is waiting.</p>
  return (
    <>
      {(Object.keys(HEADINGS) as PendingRevision['status'][]).map((status) => {
        const group = items.filter((item) => item.status === status)
        if (group.length === 0) return null
        return (
          <div key={status}>
            <h3>
              {HEADINGS[status].title} ({group.length})
            </h3>
            <p className="small muted">{HEADINGS[status].help}</p>
            <ul className="ops-pending-list">
              {group.map((item) => (
                <PendingItem key={item.id} item={item} {...actions} />
              ))}
            </ul>
          </div>
        )
      })}
    </>
  )
}
