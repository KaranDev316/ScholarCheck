"""What an operator can do: ask for another attempt, and decide what waits.

A retry goes back through fetching, extraction, the separate checker and the
gate. An approval publishes a proposal that already passed them, and the gate
runs once more as it does: an operator cannot approve an unsupported record.
Every action is logged with its target.
"""
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from app.domain.models import Opportunity
from app.ingest.queue import requeue
from app.publication.approval import Authority, current_revision
from app.publication.contracts import ValidationReport
from app.publication.gates import PublicationBlocked
from app.publication.store import publish, read_snapshot


class DecisionRefused(Exception):
    """The proposal cannot be decided now; the message says what to do instead."""


def _log(conn, action, target, channel, **detail):
    identifier = uuid4()
    conn.execute('INSERT INTO operator_actions (id, action, target, channel, detail) VALUES (%s,%s,%s,%s,%s)',
                 (identifier, action, target, channel, Jsonb(detail)))
    return identifier


def retry_candidate(conn, candidate_id: str, channel: str = 'api') -> bool:
    with conn.transaction():
        if not requeue(conn, candidate_id):
            return False
        conn.execute("UPDATE candidates SET next_trigger = 'operator' WHERE id = %s", (candidate_id,))
        _log(conn, 'retry_candidate', candidate_id, channel)
    return True


def recheck_record(conn, opportunity_id: str, channel: str = 'api') -> bool:
    """Make a record due now; the monitoring worker does the check."""
    with conn.transaction():
        row = conn.execute(
            """UPDATE monitor_state SET next_run_at = now(), held_attempts = 0 WHERE opportunity_id = %s
               AND opportunity_id IN (SELECT opportunity_id FROM publication_state WHERE assurance = 'source_checked')
               RETURNING 1""", (opportunity_id,)).fetchone()
        if row is None:
            return False
        # Asking again is also asking to reconsider a text rejected earlier.
        conn.execute("UPDATE pending_revisions SET status = 'superseded', updated_at = now() WHERE opportunity_id = %s AND status = 'rejected'", (opportunity_id,))
        _log(conn, 'recheck_record', opportunity_id, channel)
    return True


def _waiting(conn, pending_id: UUID):
    row = conn.execute("""SELECT opportunity_id, kind, status, base_revision, record, report, snapshot_ids FROM pending_revisions
                          WHERE id = %s FOR UPDATE""", (pending_id,)).fetchone()
    if row is None:
        raise DecisionRefused('That proposal does not exist.')
    return row


def approve_revision(conn, pending_id: UUID, channel: str = 'api') -> int:
    """Publish a waiting proposal. All or nothing: a refusal leaves no trace of an approval."""

    with conn.transaction():
        name, kind, status, base, record, report, snapshot_ids = _waiting(conn, pending_id)
        if status != 'awaiting_approval':
            raise DecisionRefused('Only a proposal that passed the evidence checks and is still waiting can be approved.')
        conn.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (name,))
        current = current_revision(conn, name)
        if (current[0] if current else None) != base:
            raise DecisionRefused('The published record changed after this proposal was made. Recheck it first.')
        action = _log(conn, 'approve_revision', name, channel, pending=str(pending_id), kind=kind)
        try:
            done = publish(conn, Opportunity.model_validate(record), ValidationReport.model_validate(report),
                           [read_snapshot(conn, s) for s in snapshot_ids], authority=Authority('operator_approved', action))
        except PublicationBlocked as blocked:
            raise DecisionRefused('The evidence rules refuse this proposal now: ' + '; '.join(blocked.decision.reasons[:3])) from blocked
        conn.execute("UPDATE pending_revisions SET status = 'approved', decided_at = now(), updated_at = now() WHERE id = %s", (pending_id,))
        conn.execute("""UPDATE candidates SET state = 'published', failure_category = NULL, failure_reason = NULL, updated_at = now()
                        WHERE id = %s AND state = 'awaiting_approval'""", (name,))
        conn.execute("UPDATE monitor_state SET last_success_at = coalesce(last_run_at, now()), last_outcome = 'published', last_category = NULL, held_attempts = 0, "
                     "last_detail = 'An operator approved the revision.' WHERE opportunity_id = %s", (name,))
    return done.revision


def reject_revision(conn, pending_id: UUID, note: str, channel: str = 'api') -> None:
    """Keep the published version. The reason is stored; the same source text is not proposed again."""

    if not note.strip():
        raise DecisionRefused('Say why it is rejected, so the next person knows.')
    with conn.transaction():
        name, kind, status, *_ = _waiting(conn, pending_id)
        if status not in ('awaiting_approval', 'held', 'detected'):
            raise DecisionRefused('That proposal was already decided.')
        _log(conn, 'reject_revision', name, channel, pending=str(pending_id), kind=kind, note=note.strip()[:1000])
        conn.execute("UPDATE pending_revisions SET status = 'rejected', decided_at = now(), updated_at = now(), decision_note = %s WHERE id = %s",
                     (note.strip()[:1000], pending_id))
        conn.execute("""UPDATE candidates SET state = 'on_hold', failure_category = 'operator_rejected', failure_reason = %s, updated_at = now()
                        WHERE id = %s AND state = 'awaiting_approval'""", (note.strip()[:1000], name))
