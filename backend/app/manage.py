"""Explicit database initialization and publication of the audited launch records."""
import argparse
import json
import os
from pathlib import Path

import psycopg

from app.collect.snapshot import load_artifact
from app.publication.candidate import ExtractionProposal, extract_candidate
from app.publication.contracts import ValidationReport
from app.publication.evidence_check import Adjudication, check_candidate
from app.publication.store import publish
from app.storage.opportunities import create_schema

# Each directory holds a retained proposal, its separate adjudications and the
# passing report from complete-run/. RMIT is absent on purpose: it stays held.
LAUNCH_RECORDS = ('cgrs-d', 'udem-exemption-doctoral', 'usyd-rtp-stipend')


def launch_inputs(root: Path, name: str):
    """Rebuild one launch record's candidate and report from retained artifacts."""
    directory = root / 'content/publication' / name
    proposal = ExtractionProposal.model_validate_json((directory / 'proposal.json').read_text())
    wanted = {r.snapshot_id for f in proposal.facts for r in f.readings}
    artifacts = [load_artifact(p) for p in sorted((root / 'content/snapshots').glob('*.json'))]
    snapshots = [a.snapshot for a in artifacts if a.snapshot.id in wanted]
    missing = wanted - {s.id for s in snapshots}
    if missing:
        raise SystemExit(f'{name}: retained snapshots missing: {", ".join(sorted(missing))}')
    candidate = extract_candidate(proposal, {s.id: s for s in snapshots})
    recorded = ValidationReport.model_validate_json((directory / 'complete-run/report.json').read_text())
    verdicts = [Adjudication.model_validate(v) for v in json.loads((directory / 'adjudications.json').read_text())]
    report = check_candidate(candidate, verdicts, checked_at=recorded.checked_at)
    return candidate, report, snapshots


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['init', 'publish-launch'])
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    with psycopg.connect(os.environ['DATABASE_URL']) as conn:
        create_schema(conn)
        if args.action == 'publish-launch':
            for name in LAUNCH_RECORDS:
                candidate, report, snapshots = launch_inputs(root, name)
                revision = publish(conn, candidate.opportunity, report, snapshots)
                print(revision.model_dump_json())


if __name__ == '__main__':
    main()
