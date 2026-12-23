"""Run newer publication rules over what is already published. No model, no fetch.

The saved report holds the model's answers and the saved pages hold the text,
so a stricter gate can be applied to them exactly. A record that passes gets a
revision marked ``rules_revalidated``: same facts, same check date, because
nobody read the source again. A record that fails stays public but is marked for
a recheck, and the reasons are put in the operator's queue.
"""

from app.publication.approval import REVALIDATED, current_revision, save_pending
from app.publication.gates import PublicationBlocked
from app.publication.policy import POLICY_VERSION
from app.publication.store import publish, read_snapshot


def revalidate(conn) -> dict[str, list[str]]:
    """Returns {record: reasons}; an empty list means it passed."""

    results: dict[str, list[str]] = {}
    names = [row[0] for row in conn.execute("""SELECT opportunity_id FROM publication_state WHERE assurance = 'source_checked'
                                               AND validation_policy_version <> %s ORDER BY 1""", (POLICY_VERSION,))]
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
