"""``python -m app.ingest register|run|retry|list`` — operate the candidate queue."""
import argparse
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg

from app.ingest.queue import DuplicateCandidate, check_source, claim, load_candidates, process, register
from app.operations.actions import retry_candidate
from app.publication.model_pass import configured_pass

DEFAULT_FILE = Path(__file__).resolve().parents[3] / 'content/candidates.json'


def work(dsn: str, only: str | None = None) -> list[tuple[str, str]]:
    """One worker: claim and process until nothing is due."""
    done = []
    with psycopg.connect(dsn, autocommit=True) as conn:
        while (candidate := claim(conn, only)) is not None:
            outcome = process(conn, candidate, configured_pass('EXTRACT'), configured_pass('CHECK'))
            print(f'{candidate.id}\t{outcome}', flush=True)
            done.append((candidate.id, outcome))
            if only:
                break
            stopped = conn.execute('SELECT failure_category FROM candidates WHERE id = %s', (candidate.id,)).fetchone()[0]
            if stopped == 'model_quota':
                print('stopped: the model account has no credit left; remaining candidates stay queued', flush=True)
                break
    return done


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
    args = parser.parse_args()
    dsn = os.environ['DATABASE_URL']
    if args.action == 'run':
        if configured_pass('EXTRACT') is None or configured_pass('CHECK') is None:
            raise SystemExit('Configure EXTRACT_MODEL, CHECK_MODEL and OPENAI_API_KEY first.')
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
        elif args.action == 'retry':
            for name in args.id:
                print(name, 'queued' if retry_candidate(conn, name, 'cli') else 'not waiting for a retry')
        else:
            for row in conn.execute('SELECT id, state, attempts, failure_category, left(failure_reason, 160) FROM candidates ORDER BY state, id'):
                print('\t'.join('' if v is None else str(v) for v in row))


if __name__ == '__main__':
    main()
