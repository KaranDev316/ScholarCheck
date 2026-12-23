"""Checked records as files, so a new deployment starts from the same evidence.

``export`` writes each published record with its validation report, which holds
the quoted lines, and the address, time and fingerprint of each page. The full
pages go to controlled storage, not the repository. ``load`` goes back through ``store.publish``: the gate runs
again on the retained text, so an edited or outdated file is refused, not
trusted.
"""
import json
from pathlib import Path

from app.domain.models import Opportunity
from app.publication.approval import IMPORTED
from app.publication.contracts import ValidationReport
from app.publication.evidence_files import fetch, keep
from app.publication.store import PublicationBlocked, publish, read_snapshot

DIRECTORY = Path(__file__).resolve().parents[3] / 'content/catalogue'


def export(conn, directory: Path = DIRECTORY) -> list[str]:
    directory.mkdir(parents=True, exist_ok=True)
    names = []
    for name, revision, payload, report in conn.execute("""
            SELECT r.opportunity_id, r.revision, r.payload, r.report FROM opportunity_revisions r JOIN publication_state p
            ON (p.opportunity_id = r.opportunity_id AND p.revision = r.revision)
            WHERE p.assurance = 'source_checked' ORDER BY 1""").fetchall():
        ids = conn.execute('SELECT snapshot_id FROM revision_snapshots WHERE opportunity_id = %s AND revision = %s ORDER BY 1', (name, revision)).fetchall()
        snapshots = [keep(read_snapshot(conn, row[0])) for row in ids]
        (directory / f'{name}.json').write_text(json.dumps(
            {'record': payload, 'report': report, 'sources': snapshots}, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
        names.append(name)
    return names


def read_pack(path: Path):
    pack = json.loads(path.read_text(encoding='utf-8'))
    return (Opportunity.model_validate(pack['record']), ValidationReport.model_validate(pack['report']),
            [fetch(s) for s in pack['sources']])


def load(conn, directory: Path = DIRECTORY, refused: dict[str, list[str]] | None = None) -> list[str]:
    """Publish records the database does not have; never replace a newer revision.

    With ``refused``, a record the gate holds is left out and its reasons are put
    there, so one record waiting for correction does not stop the others.
    """
    names, paths = [], sorted(directory.glob('*.json'))
    if not paths:
        raise SystemExit(f'No checked records in {directory}. Run export-catalogue where the records were published.')
    for path in paths:
        record, report, snapshots = read_pack(path)
        if conn.execute("SELECT 1 FROM publication_state WHERE opportunity_id = %s AND assurance = 'source_checked'", (record.id,)).fetchone():
            continue
        try:
            with conn.transaction():
                publish(conn, record, report, snapshots, authority=IMPORTED)
        except PublicationBlocked as held:
            if refused is None:
                raise
            refused[record.id] = list(held.decision.reasons)
            continue
        names.append(record.id)
    return names
