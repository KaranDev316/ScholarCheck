"""Run newer publication rules over what is already published. No model, no fetch.

The saved report holds the model's answers and the saved pages hold the text,
so a stricter gate can be applied to them exactly. A record that passes gets a
revision marked ``rules_revalidated``: same facts, same check date, because
nobody read the source again. A record that fails stays public but is marked for
a recheck, and the reasons are put in the operator's queue.

A record with an item already in that queue is left as it is: a new revision or
a new item would push the waiting one aside. A proposal waiting for approval is
judged by the newer rules in place; if they refuse it, it is held with reasons.
"""

from psycopg.types.json import Jsonb

from app.domain.models import Opportunity
from app.publication.approval import OPEN, REVALIDATED, current_revision, save_pending
from app.publication.contracts import ValidationReport
from app.publication.gates import PublicationBlocked, evaluate
from app.publication.policy import POLICY_VERSION
from app.publication.register import load_register
from app.publication.store import publish, read_snapshot


def _waiting_proposals(conn) -> None:
    for identifier, record, report, snapshot_ids in conn.execute(
            """SELECT id, record, report, snapshot_ids FROM pending_revisions
               WHERE status = 'awaiting_approval' AND report->>'policy_version' <> %s""", (POLICY_VERSION,)).fetchall():
        report = ValidationReport.model_validate(report).model_copy(update={'policy_version': POLICY_VERSION})
        snapshots = {name: read_snapshot(conn, name) for name in snapshot_ids}
        decision = evaluate(Opportunity.model_validate(record), report, snapshots, register=load_register())
        if decision.decision.value == 'publish':
            conn.execute('UPDATE pending_revisions SET report = %s, updated_at = now() WHERE id = %s',
                         (Jsonb(report.model_dump(mode='json')), identifier))
        else:
            conn.execute("UPDATE pending_revisions SET status = 'held', reasons = %s, updated_at = now() WHERE id = %s",
                         (Jsonb(list(decision.reasons)), identifier))


def revalidate(conn) -> dict[str, list[str]]:
    """Returns {record: reasons}; an empty list means it passed."""

    results: dict[str, list[str]] = {}
    with conn.transaction():
        _waiting_proposals(conn)
    names = [row[0] for row in conn.execute("""SELECT opportunity_id FROM publication_state WHERE assurance = 'source_checked'
                                               AND validation_policy_version <> %s AND NOT EXISTS (SELECT 1 FROM pending_revisions w
                                               WHERE w.opportunity_id = publication_state.opportunity_id AND w.status = ANY(%s))
                                               ORDER BY 1""", (POLICY_VERSION, list(OPEN)))]
    for name in names:
        with conn.transaction():
            revision, record, report = current_revision(conn, name)
            snapshots = [read_snapshot(conn, row[0]) for row in conn.execute(
                'SELECT snapshot_id FROM revision_snapshots WHERE opportunity_id = %s AND revision = %s ORDER BY 1', (name, revision)).fetchall()]
            freshness = conn.execute('SELECT freshness FROM publication_state WHERE opportunity_id = %s', (name,)).fetchone()[0]
            try:
                publish(conn, record, report.model_copy(update={'policy_version': POLICY_VERSION}), snapshots, authority=REVALIDATED)
                # Saved evidence says nothing about today's page, so freshness is not renewed.
                conn.execute('UPDATE publication_state SET freshness = %s WHERE opportunity_id = %s', (freshness, name))
                results[name] = []
            except PublicationBlocked as blocked:
                results[name] = list(blocked.decision.reasons)
                conn.execute("UPDATE publication_state SET freshness = 'needs_recheck' WHERE opportunity_id = %s", (name,))
                save_pending(conn, name, kind='change', status='held', base_revision=revision, record=record, report=report,
                             snapshot_ids=[s.id for s in snapshots], reasons=results[name], waiting_for='operator')
    return results


__all__ = ['revalidate']
