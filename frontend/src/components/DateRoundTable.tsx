import { isPassedRound } from '../data/funding'
import type { RoundView } from '../data/types'

interface DateRoundTableProps {
  rounds: readonly RoundView[]
}

function displayRoundStatus(round: RoundView): string {
  if (isPassedRound(round) && round.status === 'Deadline published') return 'Date passed'
  if (round.status === 'Confirm with provider') return 'Check with institution'
  if (round.status === 'Not published') return 'Not announced'
  return round.status
}

export function DateRoundTable({ rounds }: DateRoundTableProps) {
  return (
    <>
      <div className="table-wrap tblwrap">
        {/* Explicit roles: phones show each round as a block, which drops table semantics. */}
        <table className="round-table tbl" role="table">
          <thead role="rowgroup">
            <tr role="row">
              <th scope="col" role="columnheader">Round</th>
              <th scope="col" role="columnheader">Date</th>
              <th scope="col" role="columnheader">Status</th>
              <th scope="col" role="columnheader">Note</th>
            </tr>
          </thead>
          <tbody role="rowgroup">
            {rounds.map((round) => (
              <tr key={round.id} role="row">
                <td role="cell" data-label="Round">{round.round}</td>
                <td role="cell" data-label="Date">{round.dateAsPublished}</td>
                <td role="cell" data-label="Status">
                  <span className="tag">{displayRoundStatus(round)}</span>
                </td>
                <td role="cell" data-label="Note" className="muted small">{round.note}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small muted">
        A passed date marks that round only. Other rounds stay as they are until a source says
        otherwise.
      </p>
    </>
  )
}
