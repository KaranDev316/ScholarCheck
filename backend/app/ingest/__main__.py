"""``python -m app.ingest register|run|retry|list|check-sources|check-models`` — operate the candidate queue."""
import argparse
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg

from app.ingest.queue import DuplicateCandidate, check_source, claim, load_candidates, process, register
from app.ingest.discover import discover
from app.ingest.recover import recover
from app.operations.actions import retry_candidate
from app.publication.model_pass import ModelUnavailable, check_connection, configured_pass, missing_configuration

DEFAULT_FILE = Path(__file__).resolve().parents[3] / 'content/candidates.json'


def work(dsn: str, only: str | None = None) -> list[tuple[str, str]]:
    """One worker: claim and process until nothing is due."""
    done = []
    with psycopg.connect(dsn, autocommit=True) as conn:
        while (candidate := claim(conn, only)) is not None:
            outcome = process(conn, candidate, configured_pass('EXTRACT'), configured_pass('CHECK'), reader=configured_pass('VERIFY'))
            print(f'{candidate.id}\t{outcome}', flush=True)
            done.append((candidate.id, outcome))
            if only:
                break
            stopped = conn.execute('SELECT failure_category FROM candidates WHERE id = %s', (candidate.id,)).fetchone()[0]
            if stopped in ('model_quota', 'model_not_configured'):
                why = 'has no credit left' if stopped == 'model_quota' else 'refused the key'
                print(f'stopped: the model account {why}; remaining candidates stay queued', flush=True)
                break
    return done


def check_models() -> None:
    if missing := missing_configuration():
        raise SystemExit(f"Set {', '.join(missing)} first.")
    failed = False
    for stage in ('EXTRACT', 'CHECK'):
        passing = configured_pass(stage)
        if not hasattr(passing, 'model'):
            print(f'{stage}: uses a command, not tested')
            continue
        try:
            print(f'{stage}: {check_connection(passing)} is ready')
        except (ModelUnavailable, ValueError) as error:
            failed = True
            print(f'{stage}: {passing.model} failed: {error}')
    if failed:
        raise SystemExit(1)


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
    parser = argparse.ArgumentParser(prog='python -m app.ingest')
    actions = parser.add_subparsers(dest='action', required=True)
    actions.add_parser('register').add_argument('--file', type=Path, default=DEFAULT_FILE)
    run = actions.add_parser('run')
    run.add_argument('--workers', type=int, default=1)
    run.add_argument('--id')
    actions.add_parser('retry').add_argument('id', nargs='+')
    actions.add_parser('list')
    actions.add_parser('check-sources', help='fetch every waiting candidate without using a model').add_argument('--file', type=Path, default=DEFAULT_FILE)
    actions.add_parser('recover', help='try the sources that could not be used yet; uses no model').add_argument('--limit', type=int)
    actions.add_parser('discover', help='read the official listing pages that are due; uses no model')
    actions.add_parser('check-models', help='test the model keys with one tiny request each')
    args = parser.parse_args()
    if args.action == 'check-models':
        return check_models()
    dsn = os.environ['DATABASE_URL']
    if args.action == 'run':
        if missing := missing_configuration():
            raise SystemExit(f"Set {', '.join(missing)} first.")
        with ThreadPoolExecutor(max(1, args.workers)) as pool:
            for future in [pool.submit(work, dsn, args.id) for _ in range(1 if args.id else args.workers)]:
                future.result()
        return
    with psycopg.connect(dsn, autocommit=True) as conn:
        if args.action == 'register':
            for candidate in load_candidates(args.file):
                try:
                    print(candidate.id, 'registered' if register(conn, candidate) else 'already registered')
                except DuplicateCandidate as error:
                    print('duplicate:', error)
        elif args.action == 'check-sources':
            waiting = {row[0] for row in conn.execute("SELECT id FROM candidates WHERE state IN ('discovered', 'queued')")}
            for candidate in load_candidates(args.file):
                if candidate.id in waiting:
                    print(candidate.id, *(x for x in check_source(conn, candidate) if x), sep='\t', flush=True)
        elif args.action == 'recover':
            for name, result in recover(conn, limit=args.limit).items():
                print(name, result, sep='\t', flush=True)
        elif args.action == 'discover':
            for url, result in discover(conn).items():
                print(url, result, sep='\t', flush=True)
        elif args.action == 'retry':
            for name in args.id:
                print(name, 'queued' if retry_candidate(conn, name, 'cli') else 'not waiting for a retry')
        else:
            for row in conn.execute('SELECT id, state, attempts, failure_category, left(failure_reason, 160) FROM candidates ORDER BY state, id'):
                print('\t'.join('' if v is None else str(v) for v in row))


if __name__ == '__main__':
    main()
