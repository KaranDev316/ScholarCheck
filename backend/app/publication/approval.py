"""On what basis a checked revision becomes public, and what waits.

The system decides by itself: the evidence gate, the independent reading and a
passed reliability evaluation (``release.py``) stand behind an ``automatic``
revision. An operator can still release or reject one proposal, but nothing waits
for that. No origin is a way round the gate: ``store.publish`` runs it for all.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb

from app.domain.models import Opportunity
from app.models.public import public_record
from app.publication.contracts import ValidationReport

OPEN = ('detected', 'ready', 'held')


@dataclass(frozen=True)
class Authority:
    """On what basis a revision is being published."""

    origin: str
    action_id: UUID | None = None
    note: str | None = None


AUTOMATIC = Authority('automatic')
IMPORTED = Authority('imported', note='Loaded from the checked record files.')
REVALIDATED = Authority('rules_revalidated', note='Saved evidence checked again under newer rules; no new model answer.')


class NotReleased(Exception):
    """Every check passed, but the automatic release is closed. The proposal is kept until it opens."""

    def __init__(self, changes: list[dict], waiting_for: str = 'reliability_evaluation') -> None:
        self.changes, self.waiting_for = changes, waiting_for
        super().__init__(f'verified, waiting for {waiting_for}: ' + ', '.join(dict.fromkeys(c['field'] for c in changes)))


def _view(record: Opportunity, report: ValidationReport) -> dict[str, list[str]]:
    """What a student reads, by subject, without internal ids or timestamps."""

    shown = public_record(record, report, datetime(2000, 1, 1, tzinfo=UTC))
    line = lambda *parts: ' | '.join(str(p) for p in parts if p)
    return {
        'funding': [line(c.label, c.amount, c.currency, c.basis, c.note, *c.conditions) for c in shown.components]
                   + [line('Covers', name.replace('_', ' '), value['state']) for name, value in shown.coverage.model_dump().items()],
        'deadlines': [line(r.round, r.date_as_published, r.note) for r in shown.rounds],
        'eligibility': [line('Required' if rule.blocking else 'Preferred', rule.requirement) for rule in record.eligibility_rules],
        'study levels': sorted(shown.levels) + [line(p.name, p.institution, p.country) for p in record.programmes],
        'summary': [shown.summary],
        'identity': [shown.title, shown.provider, ', '.join(shown.countries), *shown.links.model_dump().values()],
    }


def student_changes(before: tuple[Opportunity, ValidationReport] | None, record: Opportunity, report: ValidationReport) -> list[dict]:
    new = _view(record, report)
    old = _view(*before) if before else {}
    changes = []
    for field, lines in new.items():
        previous = old.get(field, [])
        removed, added = [x for x in previous if x not in lines], [x for x in lines if x not in previous]
        if removed or added:
            changes.append({'field': field, 'before': removed, 'after': added})
    return changes


def current_revision(conn: psycopg.Connection, opportunity_id: str) -> tuple[int, Opportunity, ValidationReport] | None:
    row = conn.execute("""SELECT r.revision, r.payload, r.report FROM opportunity_revisions r JOIN publication_state p
                          ON p.opportunity_id = r.opportunity_id AND p.revision = r.revision
                          WHERE r.opportunity_id = %s AND p.assurance = 'source_checked'""", (opportunity_id,)).fetchone()
    return (row[0], Opportunity.model_validate(row[1]), ValidationReport.model_validate(row[2])) if row else None


def close_pending(conn, opportunity_id: str, status: str, note: str | None = None) -> None:
    conn.execute("""UPDATE pending_revisions SET status = %s, decided_at = now(), updated_at = now(), decision_note = coalesce(%s, decision_note)
                    WHERE opportunity_id = %s AND status = ANY(%s)""", (status, note, opportunity_id, list(OPEN)))


def save_pending(conn, opportunity_id: str, *, kind: str, status: str, base_revision: int | None = None,
                 hashes: Mapping[str, str] | None = None, lines: Iterable[str] = (), record: Opportunity | None = None,
                 report: ValidationReport | None = None, snapshot_ids: Iterable[str] = (), changes: list[dict] | None = None,
                 reasons: Iterable[str] = (), waiting_for: str | None = None) -> UUID:
    """Keep the one open item of a record; a different source or proposal replaces it, and the old one is kept as history."""

    hashes = dict(hashes or {})
    with conn.transaction():
        open_row = conn.execute('SELECT id, source_hashes, status FROM pending_revisions WHERE opportunity_id = %s AND status = ANY(%s) FOR UPDATE',
                                (opportunity_id, list(OPEN))).fetchone()
        values = (status, base_revision, Jsonb(hashes), Jsonb(list(lines)[:60]),
                  Jsonb(record.model_dump(mode='json')) if record else None, Jsonb(report.model_dump(mode='json')) if report else None,
                  Jsonb(list(snapshot_ids)), Jsonb(changes or []), Jsonb(list(reasons)), waiting_for)
        if open_row and open_row[1] == hashes and open_row[2] == 'detected':
            conn.execute("""UPDATE pending_revisions SET status=%s, base_revision=%s, source_hashes=%s, changed_lines=%s, record=%s, report=%s,
                            snapshot_ids=%s, changes=%s, reasons=%s, waiting_for=%s, updated_at=now() WHERE id=%s""", (*values, open_row[0]))
            return open_row[0]
        close_pending(conn, opportunity_id, 'superseded')
        identifier = uuid4()
        conn.execute("""INSERT INTO pending_revisions (status, base_revision, source_hashes, changed_lines, record, report, snapshot_ids,
                        changes, reasons, waiting_for, id, opportunity_id, kind) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                     (*values, identifier, opportunity_id, kind))
        return identifier


__all__ = ['AUTOMATIC', 'NotReleased', 'Authority', 'IMPORTED', 'OPEN', 'REVALIDATED', 'close_pending', 'current_revision',
           'save_pending', 'student_changes']
