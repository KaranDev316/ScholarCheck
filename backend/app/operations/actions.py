"""The only two things an operator can do: ask for another attempt.

Neither can publish. A retry goes back through fetching, extraction, the
separate checker and the gate, so an operator can repair a stuck record but
cannot approve an unsupported one.
"""
from uuid import uuid4

from app.ingest.queue import requeue


def _log(conn, action, target, channel):
    conn.execute('INSERT INTO operator_actions (id, action, target, channel) VALUES (%s,%s,%s,%s)',
                 (uuid4(), action, target, channel))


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
        _log(conn, 'recheck_record', opportunity_id, channel)
    return True
