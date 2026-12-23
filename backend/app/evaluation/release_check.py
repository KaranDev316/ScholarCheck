"""The evaluation that opens automatic publication, repeatable after every change of rules.

    select NAME   choose unseen official pages at random and save them; no model
    run NAME      take each page through the real queue; COSTS MODEL TOKENS
    score NAME    turn the hand grades into content/publication/reliability.json

The cohort is written before any model reads it, with a random seed and a cap per
provider. ``expected`` is filled in by reading the page, also before ``run``:
"publish" for a documented degree award, "refuse" for a page that is something
else. ``run`` needs its own empty database and never touches a catalogue.
"""

import argparse
import json
import os
import random
import shutil
from datetime import UTC, date, datetime
from pathlib import Path

import psycopg

from app.collect.snapshot import FetchFailed, FetchRefused, SnapshotArtifact, collect
from app.ingest.discover import candidates_on, listings, read_listing
from app.ingest.queue import Candidate, claim, process, register, says_enough, url_key
from app.publication.policy import APPROVED_SOURCE_HOSTS
from app.publication.release import RESULT, rules
from app.storage.opportunities import create_schema

ROOT = Path(__file__).resolve().parents[3]
FIELDS = ('id', 'name', 'provider', 'country', 'official_url', 'source_name', 'target')


def seen_before(benchmark: Path = ROOT / 'content') -> set[str]:
    """Every official address in the repository: catalogue, candidates and earlier test sets."""

    found: set[str] = set()
    def walk(value):
        if isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str) and value.startswith('http') and ' ' not in value:
            found.add(url_key(value))
    for path in benchmark.rglob('*.json'):
        if path.name != 'discovery.json':
            walk(json.loads(path.read_text(encoding='utf-8')))
    return found


def select(name: str, *, seed: int, size: int, cap: int, pages: Path) -> dict:
    chance, known, chosen, passed_over = random.Random(seed), seen_before(), [], []
    for listing in listings():
        try:
            named = candidates_on(read_listing(listing['url']), listing)
        except (FetchFailed, FetchRefused) as error:
            passed_over.append({'id': listing['url'], 'reason': str(error)[:200]})
            continue
        chance.shuffle(named)
        taken = 0
        for candidate in named[:cap * 6]:
            if taken == cap:
                break
            if url_key(candidate.official_url) in known:
                continue
            known.add(url_key(candidate.official_url))
            try:
                artifact = collect(candidate.official_url, allowed_hosts=APPROVED_SOURCE_HOSTS)
            except (FetchFailed, FetchRefused) as error:
                passed_over.append({'id': candidate.id, 'reason': str(error)[:200]})
                continue
            if lacking := says_enough([artifact.snapshot], candidate.source_name):
                passed_over.append({'id': candidate.id, 'reason': lacking})
                continue
            pages.mkdir(parents=True, exist_ok=True)
            (pages / f'{candidate.id}.json').write_text(artifact.model_dump_json(), encoding='utf-8')
            chosen.append({**{f: getattr(candidate, f) for f in FIELDS}, 'text_sha256': artifact.snapshot.content_hash, 'expected': None})
            taken += 1
    chance.shuffle(chosen)
    return {'what': 'Unseen official pages, chosen at random before any model read them.', 'name': name, 'seed': seed, 'chosen_at': datetime.now(UTC).isoformat(timespec='seconds'),
            'cases': chosen[:size], 'passed_over': passed_over}


def compare_set(name: str, cohorts: list[str], *, seed: int, award_pages: int = 20, other_pages: int = 4, folder: Path = ROOT / 'content/benchmark') -> dict:
    """Pages of finished tests, to run through two model setups. They were seen, so they say nothing about a release."""

    chance, cases = random.Random(seed), []
    for cohort in cohorts:
        for case in json.loads((folder / f'{cohort}.json').read_text(encoding='utf-8'))['cases']:
            cases.append({**case, 'from': cohort})
    chance.shuffle(cases)
    of = lambda expected, count: [c for c in cases if c['expected'] == expected][:count]
    return {'what': 'Pages of earlier tests, chosen at random to compare model setups. Not unseen.', 'name': name, 'seed': seed, 'unseen': False,
            'cases': of('publish', award_pages) + of('refuse', other_pages)}


def run(cohort: dict, dsn: str, *, pages: Path, passes, limit: int | None = None, tokens: int | None = None, audit: str = 'audit') -> dict[str, str]:
    from app.autopilot import STOP, tokens_today
    if any(c['expected'] not in ('publish', 'refuse') for c in cohort['cases']):
        raise SystemExit('fill in "expected" for every page before a model reads it')
    results: dict[str, str] = {}
    with psycopg.connect(dsn, autocommit=True) as conn:
        create_schema(conn)
        if conn.execute('SELECT 1 FROM opportunity_revisions LIMIT 1').fetchone():
            raise SystemExit('this database holds published records; use an empty one')
        for case in cohort['cases'][:limit]:
            if tokens is not None and tokens_today(conn) >= tokens:
                print('stopped: the token limit is reached', flush=True)
                break
            saved = SnapshotArtifact.model_validate_json((pages / f"{case['id']}.json").read_text(encoding='utf-8'))
            fetch = lambda url, saved=saved, case=case: saved if url_key(url) == url_key(case['official_url']) else collect(url, allowed_hosts=APPROVED_SOURCE_HOSTS)
            register(conn, Candidate(**{f: case[f] for f in FIELDS}, cohort='release-check'))
            if (candidate := claim(conn, case['id'])) is None:
                continue  # done in an earlier, interrupted run
            results[case['id']] = process(conn, candidate, passes('EXTRACT'), passes('CHECK'), reader=passes('VERIFY'), fetch=fetch, audit_root=pages / audit)
            print(case['id'], results[case['id']], sep='\t', flush=True)
            if conn.execute('SELECT failure_category FROM candidates WHERE id = %s', (case['id'],)).fetchone()[0] in STOP:
                break
    return results


def score(cohort: dict, grades: dict) -> dict:
    """Counts only. ``grades`` gives accurate, minor or critical for every record the system would publish."""

    if cohort.get('unseen') is False:
        raise ValueError('these pages were seen before; they cannot open the release')

    in_scope = {c['id'] for c in cohort['cases'] if c['expected'] == 'publish'}
    known = {c['id'] for c in cohort['cases']}
    if set(grades) - known or set(grades.values()) - {'accurate', 'minor', 'critical', 'held'} or known - set(grades):
        raise ValueError('every page of the cohort needs one grade: accurate, minor, critical or held')
    out = {k for k, g in grades.items() if g != 'held'}
    # A page that is no degree award has no accurate record: publishing it is a critical error.
    critical = {k for k in out if grades[k] == 'critical' or k not in in_scope}
    return {'rules': rules(), 'unseen': True, 'evaluated_on': date.today().isoformat(), 'cohort': cohort['name'], 'sources': len(in_scope), 'published': len(out),
            'accurate': len({k for k in out & in_scope if grades[k] == 'accurate'}), 'minor_errors': len({k for k in out if grades[k] == 'minor'} - critical),
            'critical_errors': len(critical), 'out_of_scope_refused': len(known - in_scope - out)}


def main():
    parser = argparse.ArgumentParser(prog='python -m app.evaluation.release_check')
    parser.add_argument('action', choices=['select', 'compare', 'run', 'score'])
    parser.add_argument('name')
    parser.add_argument('--seed', type=int, default=int(date.today().strftime('%Y%m%d')))
    parser.add_argument('--size', type=int, default=30)
    parser.add_argument('--cap', type=int, default=5, help='most pages from one provider')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--audit', default='audit', help='folder for the answers of this run, one for each model setup')
    parser.add_argument('--of', nargs='*', default=[], help='finished tests to take the pages of a comparison from')
    parser.add_argument('--tokens', type=int, help='stop before a page once this many model tokens are used')
    args = parser.parse_args()
    path, pages = ROOT / f'content/benchmark/{args.name}.json', ROOT / f'var/evaluation/{args.name}'
    if args.action == 'compare':
        if path.exists():
            raise SystemExit(f'{path} exists; a set is chosen once')
        chosen = compare_set(args.name, args.of, seed=args.seed)
        pages.mkdir(parents=True, exist_ok=True)
        for case in chosen['cases']:
            shutil.copy(ROOT / f"var/evaluation/{case['from']}/{case['id']}.json", pages)
        path.write_text(json.dumps(chosen, indent=1, ensure_ascii=False), encoding='utf-8')
        print(f"{len(chosen['cases'])} pages chosen")
        return
    if args.action == 'select':
        if path.exists():
            raise SystemExit(f'{path} exists; a cohort is chosen once')
        cohort = select(args.name, seed=args.seed, size=args.size, cap=args.cap, pages=pages)
        path.write_text(json.dumps(cohort, indent=1, ensure_ascii=False), encoding='utf-8')
        print(f"{len(cohort['cases'])} pages chosen, {len(cohort['passed_over'])} passed over")
    elif args.action == 'run':
        from app.publication.model_pass import configured_pass
        run(json.loads(path.read_text(encoding='utf-8')), os.environ['EVALUATION_DATABASE_URL'], pages=pages, passes=configured_pass, limit=args.limit, tokens=args.tokens, audit=args.audit)
    else:
        grades = json.loads(path.with_name(f'{args.name}-grades.json').read_text(encoding='utf-8'))['grades']
        result = score(json.loads(path.read_text(encoding='utf-8')), {k: v['grade'] for k, v in grades.items()})
        RESULT.write_text(json.dumps(result, indent=2), encoding='utf-8')
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
