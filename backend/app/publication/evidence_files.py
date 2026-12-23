"""Full page copies, kept outside the repository.

The repository holds what a claim needs: the quoted lines, the address, the
time and a fingerprint of the page. The page itself is somebody else's text, so
it lives in controlled storage (``SCHOLARCHECK_EVIDENCE_DIR``, by default the
ignored ``var/evidence``) and in the database. A copy that does not match the
fingerprint is refused.
"""
import json
import os
from pathlib import Path

from app.publication.contracts import SourceSnapshot


class EvidenceMissing(RuntimeError):
    """A page a record rests on is not in controlled storage, or is not the same page."""


def directory() -> Path:
    default = Path(__file__).resolve().parents[3] / 'var/evidence'
    return Path(os.getenv('SCHOLARCHECK_EVIDENCE_DIR') or default)


def keep(snapshot: SourceSnapshot) -> dict:
    """Store the page and return the line of provenance the repository may hold."""
    path = directory() / 'pages' / f'{snapshot.fingerprint}.json'
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(snapshot.model_dump(mode='json'), indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    return {**snapshot.model_dump(mode='json', exclude={'body'}), 'text_sha256': snapshot.content_hash, 'fingerprint': snapshot.fingerprint}


def fetch(source: dict) -> SourceSnapshot:
    path = directory() / 'pages' / f"{Path(source['fingerprint']).name}.json"
    if not path.exists():
        raise EvidenceMissing(f"The retained page {source['id']} is not in {path.parent}. Restore the evidence backup first.")
    snapshot = SourceSnapshot.model_validate_json(path.read_text(encoding='utf-8'))
    if snapshot.fingerprint != source['fingerprint'] or snapshot.content_hash != source['text_sha256']:
        raise EvidenceMissing(f"The retained page {source['id']} does not match its fingerprint.")
    return snapshot


__all__ = ['EvidenceMissing', 'directory', 'fetch', 'keep']
