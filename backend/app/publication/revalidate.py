"""Run newer publication rules over what is already published. No model, no fetch.

The saved report holds the model's answers and the saved pages hold the text,
so a stricter gate can be applied to them exactly. A record that passes gets a
revision marked ``rules_revalidated``: same facts, same check date, because
nobody read the source again. A record that fails stays public but is marked for
a recheck, which the monitor does by itself; the reasons are kept.

A record with an item already in that queue is left as it is: a new revision or
a new item would push the waiting one aside. A verified proposal that waits for
the release is judged by the newer rules in place (``release_ready``).
"""

from app.publication.approval import OPEN, REVALIDATED, current_revision, save_pending
from app.publication.gates import PublicationBlocked
from app.publication.policy import POLICY_VERSION
from app.publication.release import release_ready
from app.publication.store import publish, read_snapshot


def revalidate(conn) -> dict[str, list[str]]:
    """Returns {record: reasons}; an empty list means it passed."""

    results: dict[str, list[str]] = {}
    release_ready(conn)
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
                             snapshot_ids=[s.id for s in snapshots], reasons=results[name], waiting_for='next_attempt')
    return results


__all__ = ['revalidate']
