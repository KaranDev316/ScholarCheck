import { displayUrl, formatDate, sourceResultText } from '../data/format'
import type { EvidenceEntry, SourceCheck } from '../data/types'

function SourceResult({ result }: { result: SourceCheck['result'] }) {
  if (result === 'matches') return <span className="result">{sourceResultText(result)}</span>
  return <strong>{sourceResultText(result)}</strong>
}

interface EvidenceBlockProps {
  recordId?: string
  evidence?: readonly EvidenceEntry[]
  sourceCheck: SourceCheck | null
  fallbackUrl: string
}

export function EvidenceBlock({
  recordId,
  evidence,
  sourceCheck,
  fallbackUrl,
}: EvidenceBlockProps) {
  if (!evidence || evidence.length === 0) {
    return (
      <div className="evidence reading">
        <div className="small muted">
          Source:{' '}
          <a href={fallbackUrl} target="_blank" rel="noreferrer">
            {displayUrl(fallbackUrl)}
          </a>
          {sourceCheck ? (
            <>
              {' '}
              · Saved {formatDate(sourceCheck.checkedAt)} ·{' '}
              <SourceResult result={sourceCheck.result} />
            </>
          ) : null}
        </div>
      </div>
    )
  }

  return (
    <div className="evidence-list">
      {evidence.map((entry) => (
        <div
          className="evidence reading"
          id={recordId ? `${recordId}-ev${entry.number}` : undefined}
          key={entry.number}
        >
          <div className="small muted">
            <strong>{entry.claim}</strong>
          </div>
          <blockquote>“{entry.passage}”</blockquote>
          <div className="small muted">
            Source:{' '}
            <a href={entry.url} target="_blank" rel="noreferrer">
              {displayUrl(entry.url)}
            </a>{' '}
            · Saved {formatDate(entry.savedAt)} ·{' '}
            <SourceResult result={sourceCheck?.result ?? 'matches'} />
          </div>
        </div>
      ))}
    </div>
  )
}
