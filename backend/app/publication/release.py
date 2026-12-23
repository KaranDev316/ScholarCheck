"""Whether the system may publish on its own decision, and what it does when it may.

Removing a person's approval is safe only if what replaces it has been shown to
work. The three locks are, in order: the evidence gate, the independent reading
(``assurance.py``), and this one: a measured evaluation on official pages the
system had never seen. Its result is ``content/publication/reliability.json`` and
counts only for the rules it was measured with, so a changed rule closes the
release again until the evaluation is repeated.

Records that pass the first two locks while this one is closed wait as ``ready``.
Nobody has to look at them: ``release_ready`` publishes them when it opens.
"""

import json
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from app.domain.models import Opportunity
from app.publication.approval import close_pending, current_revision
from app.publication.assurance import ASSURANCE_VERSION
from app.publication.contracts import ValidationReport
from app.publication.policy import POLICY_VERSION

RESULT = Path(__file__).resolve().parents[3] / 'content/publication/reliability.json'
MINIMUM_SOURCES = 20
MINIMUM_ACCURATE = 0.8


def rules() -> str:
    return f'{POLICY_VERSION}+{ASSURANCE_VERSION}'


def reliability(path: Path | None = None) -> tuple[bool, str]:
    """``(open, why)``. Worked out from the counts; a "passed" written in the file is not read."""

    try:
        data = json.loads((path or RESULT).read_text(encoding='utf-8'))
        counts = {k: int(data[k]) for k in ('sources', 'accurate', 'published', 'critical_errors')}
        tested, unseen = data['rules'], data['unseen'] is True
    except (OSError, ValueError, KeyError, TypeError):
        return False, 'no reliability evaluation is recorded'
    if tested != rules():
        return False, f'the evaluation was made with {tested}, not with the current rules'
    if not unseen:
        return False, 'the evaluation did not use unseen sources'
    if counts['sources'] < MINIMUM_SOURCES:
        return False, f"only {counts['sources']} sources were evaluated; {MINIMUM_SOURCES} are needed"
    if counts['critical_errors']:
        return False, f"the evaluation found {counts['critical_errors']} critical errors"
    if counts['accurate'] > counts['published'] or counts['accurate'] < MINIMUM_ACCURATE * counts['sources']:
        return False, f"{counts['accurate']} of {counts['sources']} sources became accurate records; {MINIMUM_ACCURATE:.0%} are needed"
    return True, 'the evaluation passed'


def paused(conn: psycopg.Connection) -> bool:
    row = conn.execute("SELECT value FROM platform_settings WHERE name = 'publication_paused'").fetchone()
    return bool(row and row[0])


def pause(conn: psycopg.Connection, value: bool) -> None:
    """An optional switch for an incident. Nothing depends on anybody using it."""

    conn.execute("""INSERT INTO platform_settings (name, value) VALUES ('publication_paused', %s)
                    ON CONFLICT (name) DO UPDATE SET value = EXCLUDED.value, updated_at = now()""", (Jsonb(value),))


def closed_because(conn: psycopg.Connection) -> str | None:
    """Why nothing new may be published now, or None."""

    if paused(conn):
        return 'publication_paused'
    return None if reliability()[0] else 'reliability_evaluation'


def reports_on_same_pages(conn: psycopg.Connection, record: Opportunity, snapshot_ids) -> list[tuple[str, ValidationReport]]:
    """The published records that quote one of these pages."""

    return [(name, ValidationReport.model_validate(report)) for name, report in conn.execute(
        """SELECT DISTINCT ON (r.opportunity_id) r.opportunity_id, r.report FROM opportunity_revisions r
           JOIN publication_state p ON (p.opportunity_id = r.opportunity_id AND p.revision = r.revision)
           JOIN revision_snapshots s ON (s.opportunity_id = r.opportunity_id AND s.revision = r.revision)
           WHERE p.assurance = 'source_checked' AND r.opportunity_id <> %s AND s.snapshot_id = ANY(%s)""",
        (record.id, list(snapshot_ids))).fetchall()]


def release_ready(conn: psycopg.Connection) -> dict[str, str]:
    """Judge every ready proposal by today's rules and publish it if the release is open.

    A proposal that no longer passes is held with its reasons and read again; it
    never stays "ready" on the strength of an older check. Returns {record: result}.
    """

    from app.publication.approval import NotReleased
    from app.publication.gates import PublicationBlocked
    from app.publication.store import NotAssured, publish, read_snapshot
    results = {}
    for identifier, name, base, record, report, ids in conn.execute(
            """SELECT id, opportunity_id, base_revision, record, report, snapshot_ids FROM pending_revisions
               WHERE status = 'ready' ORDER BY created_at""").fetchall():
        reasons = None
        with conn.transaction():
            conn.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (name,))
            current = current_revision(conn, name)
            if (current[0] if current else None) != base:
                close_pending(conn, name, 'superseded', 'The published record changed after this proposal was made.')
                results[name] = 'superseded'
                continue
            report = ValidationReport.model_validate(report).model_copy(update={'policy_version': POLICY_VERSION})
            try:
                publish(conn, Opportunity.model_validate(record), report, [read_snapshot(conn, i) for i in ids])
                close_pending(conn, name, 'resolved', 'Published by the automatic decision.')
                conn.execute("""UPDATE candidates SET state = 'published', failure_category = NULL, failure_reason = NULL,
                                next_attempt_at = NULL, updated_at = now() WHERE id = %s AND state = 'ready'""", (name,))
                conn.execute("""UPDATE monitor_state SET last_success_at = coalesce(last_run_at, now()), last_outcome = 'published',
                                last_category = NULL, held_attempts = 0, last_detail = 'The verified revision was published automatically.'
                                WHERE opportunity_id = %s AND %s""", (name, base is not None))
                results[name] = 'published'
            except NotReleased as waiting:
                conn.execute('UPDATE pending_revisions SET waiting_for = %s, report = %s, updated_at = now() WHERE id = %s',
                             (waiting.waiting_for, Jsonb(report.model_dump(mode='json')), identifier))
                results[name] = waiting.waiting_for
            except NotAssured as refused:
                reasons = refused.reasons
            except PublicationBlocked as blocked:
                reasons = list(blocked.decision.reasons)
            if reasons is not None:
                conn.execute("""UPDATE pending_revisions SET status = 'held', reasons = %s, waiting_for = 'next_attempt', updated_at = now()
                                WHERE id = %s""", (Jsonb(reasons), identifier))
                from app.ingest.queue import defer
                defer(conn, name, reasons)
                results[name] = 'held'
    return results


__all__ = ['closed_because', 'pause', 'paused', 'release_ready', 'reliability', 'reports_on_same_pages', 'rules']
