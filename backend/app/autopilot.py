"""``python -m app.autopilot`` — the one process that keeps the catalogue going.

Each round it finds new awards, reads what is due, rechecks what is published and
releases what is verified. No step waits for a person and a fault in one step or
one record does not stop the others. It may be started twice: listings, candidates
and rechecks are leased or locked in the database.

``DAILY_TOKEN_LIMIT`` bounds the model use of a day. When it is reached, pages are
still fetched and changes still saved; reading them waits for the next day.
"""

import argparse
import logging
import os
import time
from datetime import UTC, datetime

import psycopg

from app.ingest.discover import discover
from app.ingest.queue import claim, process
from app.ingest.recover import recover
from app.monitoring.worker import heartbeat, run_due
from app.publication.model_pass import configured_pass
from app.publication.release import closed_because, release_ready

log = logging.getLogger('scholarcheck.autopilot')

TOKENS_A_DAY = 3_000_000
PER_ROUND = 20
STOP = ('model_quota', 'model_not_configured')


def tokens_today(conn, now: datetime | None = None) -> int:
    day = (now or datetime.now(UTC)).date()
    return int(conn.execute("""SELECT coalesce((SELECT sum(tokens) FROM candidate_attempts WHERE started_at >= %(d)s), 0)
                                    + coalesce((SELECT sum(tokens) FROM monitor_runs WHERE attempted_at >= %(d)s), 0)""",
                            {'d': datetime(day.year, day.month, day.day, tzinfo=UTC)}).fetchone()[0])


def ingest_due(conn, extractor, checker, reader=None, *, limit: int = PER_ROUND, budget: int = TOKENS_A_DAY, **options) -> dict[str, str]:
    """Process waiting candidates within the round's and the day's limits."""

    results: dict[str, str] = {}
    while len(results) < limit and tokens_today(conn) < budget and (candidate := claim(conn)) is not None:
        results[candidate.id] = process(conn, candidate, extractor, checker, reader=reader, **options)
        if conn.execute('SELECT failure_category FROM candidates WHERE id = %s', (candidate.id,)).fetchone()[0] in STOP:
            break  # the account, not the page, is the problem: the rest stays queued
    return results


def step(name: str, action):
    try:
        done = action()
        log.info('%s: %s', name, done)
        return done
    except psycopg.OperationalError:
        raise
    except Exception:
        log.exception('%s failed; the next round tries again', name)
        return None


def run_round(dsn: str, *, passes=configured_pass, budget: int | None = None, fetch=None, listing_fetch=None, audit_root=None) -> dict:
    """One pass over everything that is due. Returns what each step did."""

    budget = int(os.getenv('DAILY_TOKEN_LIMIT') or TOKENS_A_DAY) if budget is None else budget
    extractor, checker, reader = passes('EXTRACT'), passes('CHECK'), passes('VERIFY')
    done = {}
    places = (lambda kind: {'audit_root': audit_root / kind} if audit_root else {})
    with psycopg.connect(dsn, autocommit=True) as conn:
        done['discovered'] = step('discovery', lambda: discover(conn, **({'fetch': listing_fetch} if listing_fetch else {})))
        done['recovered'] = step('recovery', lambda: recover(conn, limit=PER_ROUND, **({'fetch': fetch} if fetch else {})))
        spent = tokens_today(conn) >= budget
        if extractor and checker and not spent:
            done['ingested'] = step('candidates', lambda: ingest_due(conn, extractor, checker, reader, budget=budget, fetch=fetch, **places('ingest')))
    # Without a model the pages are still fetched, so no change is missed.
    reading = (extractor, checker, reader) if not spent else (None, None, None)
    done['monitored'] = step('rechecks', lambda: run_due(dsn, extractor=reading[0], checker=reading[1], reader=reading[2], fetch=fetch, **places('monitoring')))
    with psycopg.connect(dsn, autocommit=True) as conn:
        done['released'] = step('release', lambda: release_ready(conn))
        done['release_closed'] = closed_because(conn)
        done['tokens_today'] = tokens_today(conn)
    return done


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
    parser = argparse.ArgumentParser(description='Find, read, verify, publish and recheck scholarships without a person.')
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--interval', type=int, default=900)
    args = parser.parse_args()
    dsn, started = os.environ['DATABASE_URL'], datetime.now(UTC)
    while True:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                heartbeat(conn, started, args.interval, 'configured' if configured_pass('EXTRACT') and configured_pass('CHECK') else 'not_configured')
            print(run_round(dsn), flush=True)
        except psycopg.OperationalError:
            if args.once:
                raise
            log.exception('database unavailable; trying again later')
        if args.once:
            return
        time.sleep(args.interval)


if __name__ == '__main__':
    main()
