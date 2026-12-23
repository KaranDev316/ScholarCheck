"""Scheduled rechecks of every published record.

``run_due`` is the dispatcher: it takes the records whose next check has come,
one at a time, and is safe to start twice. ``monitor`` rechecks one record:

* ``unchanged`` / ``immaterial`` — the source still says what was published;
* ``published`` — the change was read, verified and published, or the evidence was renewed;
* ``held`` — a change waits: for the model service, for the release, or for a page
  that supports a record. It is kept in ``pending_revisions``, read again on a
  schedule, and never dropped;
* ``failed`` — the source or the model could not be reached.

Only a revision that passes the gate and the independent reading replaces what
students see. Until then the last verified revision stays, and the facts whose
quoted line left the page are marked as uncertain (``uncertain``), so they are not
shown as confirmed. A failed fetch never rewrites a record: it is recorded and
retried; after ``HIDE_AFTER`` without a successful check the record is left out of
the catalogue until its source can be read again. Only addresses already backing
the record are fetched.
"""
import argparse
import json
import logging
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from app.collect.extract import PARSER_VERSIONS
from app.collect.snapshot import PARSER_VERSION, SnapshotExists, collect, write_artifact
from app.ingest.queue import LISTED, classify, hold_category, retained
from app.monitoring.changes import changed_lines, is_material
from app.domain.models import Opportunity
from app.publication import meaning
from app.publication.approval import OPEN, NotReleased, close_pending, current_revision, save_pending, student_changes
from app.publication.assurance import SOURCE_CODES, findings
from app.publication.contracts import DecisionType, ValidationReport
from app.publication.draft import identity_of
from app.publication.gates import excerpt_in_text
from app.publication.pipeline import validate
from app.publication.policy import APPROVED_SOURCE_HOSTS, POLICY_VERSION, is_approved_source
from app.publication.self_check import SelfCorrecting, describe
from app.publication.store import NotAssured, publish, read_snapshot

log = logging.getLogger('scholarcheck.monitor')

CADENCE = timedelta(hours=24)
MAX_BACKOFF_HOURS = 24
# A held change is read again on this many later days, then once a week: the same
# page seldom gives another answer, and a changed one is read at once.
HELD_RETRIES = 2
HELD_LATER = 7
HIDE_AFTER = timedelta(days=30)
# A change found while the model service is away is tried again soon after.
OUTAGE_RETRY = timedelta(hours=2)
MODEL_OUTAGE = ('model_unavailable', 'model_quota', 'model_not_configured')
STALE_AFTER = timedelta(hours=72)
DISPATCH_LOCK = 'scholarcheck-monitor-dispatch'
SUCCESS = ('unchanged', 'immaterial', 'published')


def monitored_fetch(url, parser_version=PARSER_VERSION):
    """Collect with the rendering the baseline used, so a parser upgrade is not a source change."""
    return collect(url, allowed_hosts=APPROVED_SOURCE_HOSTS, parser_version=parser_version)


def _links_at_new_addresses(identity, moved):
    links = {name: moved.get(str(url), str(url)) for name, url in identity['links'].items()}
    return {**identity, 'links': links}


def monitor(conn, opportunity_id, *, fetch=None, extractor=None, checker=None,
            audit_root=Path('var/monitoring'), force=False, now=None, trigger='schedule', reader=None):
    now = now or datetime.now(UTC)
    clock = time.monotonic()
    # A transaction lock covers fetch, validation and publication; a second worker
    # returns promptly rather than doing duplicate network or model work.
    with conn.transaction():
        if not conn.execute('SELECT pg_try_advisory_xact_lock(hashtext(%s))', (opportunity_id,)).fetchone()[0]:
            return 'busy'
        current = conn.execute("SELECT revision, validation_policy_version FROM publication_state WHERE opportunity_id=%s AND assurance='source_checked'", (opportunity_id,)).fetchone()
        if not current:
            raise ValueError('Monitoring requires a published record')
        revision, checked_policy = current
        conn.execute('INSERT INTO monitor_state(opportunity_id) VALUES (%s) ON CONFLICT DO NOTHING', (opportunity_id,))
        due, failures, previous_hashes, held_attempts, last_outcome = conn.execute(
            'SELECT next_run_at, failures, last_hashes, held_attempts, last_outcome FROM monitor_state WHERE opportunity_id=%s FOR UPDATE',
            (opportunity_id,)).fetchone()
        if not force and due > now:
            return 'not_due'
        old = {}
        for row in conn.execute('SELECT snapshot_id FROM revision_snapshots WHERE opportunity_id=%s AND revision=%s', (opportunity_id, revision)):
            snapshot = read_snapshot(conn, row[0])
            old[str(snapshot.url)] = snapshot
        payload = conn.execute('SELECT payload FROM opportunity_revisions WHERE opportunity_id=%s AND revision=%s', (opportunity_id, revision)).fetchone()[0]
        renderings = {url: s.parser_version if s.parser_version in PARSER_VERSIONS else PARSER_VERSION for url, s in old.items()}
        if fetch is None:
            fetch = lambda url: monitored_fetch(url, renderings[url])
        identifier = uuid4()
        audit = audit_root / str(identifier)
        outcome, category, reasons, detail, hashes, proposal = 'failed', None, [], '', {}, None
        same_text = moved = changed = outage = False
        rules_note = f'It was checked under older rules than {POLICY_VERSION} and still needs a full recheck.'
        flaws = []
        try:
            snapshots, moved = [], {}
            for url in sorted(old):
                if not is_approved_source(url, APPROVED_SOURCE_HOSTS):
                    raise ValueError('Source no longer approved')
                artifact = fetch(url)
                if not is_approved_source(artifact.snapshot.url, APPROVED_SOURCE_HOSTS):
                    raise ValueError('Redirect destination is not approved')
                try:
                    write_artifact(artifact, audit_root / 'snapshots')
                except SnapshotExists as exists:
                    if not exists.same_text:
                        raise
                snapshot = retained(conn, artifact.snapshot)
                if str(snapshot.url) != url:
                    moved[url] = str(snapshot.url)
                snapshots.append((url, snapshot))
                hashes[url] = artifact.snapshot.content_hash
            same_text = all(hashes[url] == old[url].content_hash for url in old)
            passages = [e['passage'] for e in payload.get('evidence', [])]
            flaws = published_flaws(conn, opportunity_id, revision, old)
            outdated = checked_policy != POLICY_VERSION or bool(flaws)
            material = moved or any(is_material(old[url], snapshot, passages) for url, snapshot in snapshots)
            changed = bool(material) and not (same_text and not moved)
            waiting = conn.execute('SELECT status, source_hashes FROM pending_revisions WHERE opportunity_id=%s AND status=ANY(%s)',
                                   (opportunity_id, list(OPEN))).fetchone()
            rejected = conn.execute("""SELECT 1 FROM pending_revisions WHERE opportunity_id=%s AND status='rejected' AND source_hashes=%s""",
                                    (opportunity_id, Jsonb(hashes))).fetchone()
            if changed and not (waiting and waiting[1] == hashes) and not (rejected and not force):
                # Keep the detection itself first: whatever fails next, the change is not forgotten.
                save_pending(conn, opportunity_id, kind='change', status='detected', base_revision=revision, hashes=hashes,
                             lines=[line for url, s in snapshots for line in changed_lines(old[url].body, s.body)],
                             snapshot_ids=[s.id for _, s in snapshots], waiting_for='extraction')
            if waiting and waiting[0] == 'ready' and waiting[1] == hashes and not force:
                outcome, category = 'held', 'ready'
                detail = 'A verified revision for this source is published when the automatic release opens; the published version is unchanged.'
            elif changed and rejected and not force:
                outcome, category = 'held', 'change_rejected'
                detail = 'An operator rejected the revision proposed for this source text. It is read again when the page changes or a recheck is requested.'
            elif same_text and not moved and not (outdated and extractor and checker):
                outcome, detail = 'unchanged', 'The source text is unchanged.'
                if waiting:  # the page went back to what was published
                    close_pending(conn, opportunity_id, 'resolved', 'The source returned to the published text.')
                if outdated:
                    category = 'rules_changed'
                    detail += ' ' + rules_note
            elif not same_text and not material and not outdated:
                outcome, detail = 'immaterial', 'The page changed, but not in anything the record relies on.'
                if waiting:
                    close_pending(conn, opportunity_id, 'resolved', 'The page no longer differs in anything the record relies on.')
            elif last_outcome == 'held' and hashes == previous_hashes and not force and held_attempts > HELD_RETRIES and held_attempts % HELD_LATER:
                outcome, category = 'held', 'unresolved_change'
                detail = 'The same changed source is still held. It is read again within a week, or as soon as it changes.'
            elif extractor is None or checker is None:
                outcome, category, detail = 'held', 'model_not_configured', 'The source changed. The change is saved and waits until extraction and checking are configured.'
                outage = True
            else:
                identity = _links_at_new_addresses(identity_of(payload), moved)
                levels = sorted({p['degree_level'] for p in payload.get('programmes', [])})
                candidate, report, decision = validate(
                    [s for _, s in snapshots], SelfCorrecting(extractor, retries=1), checker, audit,
                    previous_record=payload, identity=identity, study_levels=levels, repairs=1, reader=reader,
                    listed=_listed(conn, opportunity_id, payload['funder']))
                if candidate.opportunity.id != opportunity_id:
                    raise ValueError('Extraction changed the registered opportunity identity')
                if decision.decision is DecisionType.PUBLISH:
                    pages = [s for _, s in snapshots]
                    before = current_revision(conn, opportunity_id)
                    try:
                        with conn.transaction():
                            publish(conn, candidate.opportunity, report, pages)
                        fields = ', '.join(c['field'] for c in student_changes(before[1:], candidate.opportunity, report))
                        outcome = 'published'
                        detail = (f'The change was verified and published. It affects: {fields}.' if fields else
                                  'The current source supports the same facts; the evidence was renewed.')
                        close_pending(conn, opportunity_id, 'resolved', detail)
                    except NotReleased as needed:
                        save_pending(conn, opportunity_id, kind='change', status='ready', base_revision=revision, hashes=hashes,
                                     lines=[line for url, s in snapshots for line in changed_lines(old[url].body, s.body)],
                                     record=candidate.opportunity, report=report, snapshot_ids=[s.id for s in pages],
                                     changes=needed.changes, waiting_for=needed.waiting_for)
                        outcome, category = 'held', 'ready'
                        fields = ', '.join(dict.fromkeys(c['field'] for c in needed.changes))
                        detail = f'A checked revision changes {fields} and is published when the automatic release opens; the published version is unchanged.'
                    except NotAssured as refused:
                        reasons = refused.reasons
                else:
                    reasons = list(decision.reasons)
                if reasons:
                    outcome = 'held'
                    category, detail = hold_category(reasons), 'The proposed revision is not fully supported; the published version is unchanged.'
                    save_pending(conn, opportunity_id, kind='change', status='held', base_revision=revision, hashes=hashes,
                                 lines=[line for url, s in snapshots for line in changed_lines(old[url].body, s.body)],
                                 record=candidate.opportunity, report=report, snapshot_ids=[s.id for _, s in snapshots],
                                 reasons=reasons, waiting_for='next_attempt')
        except Exception as exc:
            category = classify(exc)
            # A page that was read but could not be turned into a record is held;
            # a page or model that could not be reached is a failure.
            outcome = 'held' if category == 'extraction' else 'failed'
            reasons = list(getattr(exc, 'problems', None) or [describe(exc) if category != 'internal' else type(exc).__name__])
            detail = 'The published version is unchanged. ' + FAILURE_DETAIL.get(category, 'The recheck could not finish.')
            if same_text and not moved and category in MODEL_OUTAGE:
                # The source was read and still says what was published. Only the
                # recheck under newer rules could not run.
                outcome, category = 'unchanged', 'rules_changed'
                detail = f'The source text is unchanged. {rules_note} The model service was not available for it.'
            elif category in MODEL_OUTAGE and hashes.keys() == old.keys():
                # The page was read and its change is saved. The model, not the source, is missing.
                outcome, outage = 'held', True
                detail = 'The source changed. The change is saved and waits for the model service; the published version is unchanged. ' + FAILURE_DETAIL[category]
            elif outcome == 'held' and changed:
                save_pending(conn, opportunity_id, kind='change', status='held', base_revision=revision, hashes=hashes,
                             lines=[line for url, s in snapshots for line in changed_lines(old[url].body, s.body)],
                             snapshot_ids=[s.id for _, s in snapshots], reasons=reasons, waiting_for='next_attempt')
            if category == 'internal':
                log.exception('monitoring %s failed', opportunity_id)
        if outcome == 'held' and (audit / 'proposal.json').exists():
            proposal = json.loads((audit / 'proposal.json').read_text())
        failures = failures + 1 if outcome == 'failed' else 0
        # An outage is not an attempt: it must not use up the retries of a real refusal.
        if outage:
            held_attempts = held_attempts if hashes == previous_hashes else 0
        else:
            held_attempts = (held_attempts + 1 if hashes == previous_hashes else 1) if outcome == 'held' else 0
        wait = (timedelta(hours=min(MAX_BACKOFF_HOURS, 2 ** min(failures, 5))) if failures else
                OUTAGE_RETRY if outage else CADENCE)
        success = outcome in SUCCESS
        tokens = json.loads((audit / 'usage.json').read_text())['totals']['total_tokens'] if (audit / 'usage.json').exists() else None
        doubtful = _uncertain(conn, opportunity_id, revision, old, snapshots) if outcome == 'held' and hashes.keys() == old.keys() else []
        if outcome != 'published' and any(f.field.startswith('round') for f in flaws):
            doubtful = sorted({*doubtful, 'round:*'})  # a date we know to be wrong is not shown as confirmed
        conn.execute(
            '''UPDATE monitor_state SET next_run_at=%s, failures=%s, last_hashes=%s, held_attempts=%s, last_run_at=%s,
                   last_success_at=CASE WHEN %s THEN %s ELSE last_success_at END, last_outcome=%s, last_category=%s, last_detail=%s,
                   uncertain=CASE WHEN %s = 'failed' THEN uncertain ELSE %s END
               WHERE opportunity_id=%s''',
            (now + wait, failures, Jsonb(hashes if outcome != 'failed' else previous_hashes), held_attempts, now,
             success, now, outcome, category, detail, outcome, Jsonb(doubtful), opportunity_id))
        freshness = 'stale' if outcome == 'failed' else 'needs_recheck' if outcome == 'held' or category == 'rules_changed' else 'current'
        conn.execute('UPDATE publication_state SET freshness=%s WHERE opportunity_id=%s', (freshness, opportunity_id))
        final = conn.execute('SELECT revision FROM publication_state WHERE opportunity_id=%s', (opportunity_id,)).fetchone()[0]
        conn.execute(
            '''INSERT INTO monitor_runs(id,opportunity_id,attempted_at,outcome,detail,snapshot_hashes,category,reasons,seconds,trigger,proposal,revision,tokens)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
            (identifier, opportunity_id, now, outcome, detail, Jsonb(hashes), category, Jsonb(reasons),
             round(time.monotonic() - clock, 1), trigger, Jsonb(proposal) if proposal else None, final, tokens))
    log.info('record=%s outcome=%s category=%s', opportunity_id, outcome, category)
    return outcome


def _listed(conn, opportunity_id: str, funder: str) -> bool:
    """Whether the provider shown is only known from the list on which the award was found."""

    row = conn.execute('SELECT cohort, provider FROM candidates WHERE id=%s', (opportunity_id,)).fetchone()
    return bool(row and row[0] in LISTED and row[1] == funder)


def published_flaws(conn, opportunity_id: str, revision: int, old) -> list:
    """Mistakes the independent reading finds in what is public: found once a rule is added after publication.

    Left out is what reading the same page again cannot settle, so an unchanged page does not cost a model call for it.
    """

    record, report = conn.execute('SELECT payload, report FROM opportunity_revisions WHERE opportunity_id=%s AND revision=%s', (opportunity_id, revision)).fetchone()
    found = findings(Opportunity.model_validate(record), ValidationReport.model_validate(report), {s.id: s for s in old.values()})
    return [f for f in found if f.code not in SOURCE_CODES]


def _uncertain(conn, opportunity_id: str, revision: int, old, snapshots) -> list[str]:
    """The subjects of published facts whose quoted line is no longer on the page."""

    report = conn.execute('SELECT report FROM opportunity_revisions WHERE opportunity_id=%s AND revision=%s', (opportunity_id, revision)).fetchone()[0]
    now_text = {old[url].id: s.body for url, s in snapshots}
    gone = {f['subject'] for f in report['facts']['facts'] for r in f['readings']
            if r['snapshot_id'] in now_text and not excerpt_in_text(now_text[r['snapshot_id']], r['excerpt'])}
    lines = [line[2:] for url, s in snapshots for line in changed_lines(old[url].body, s.body)]
    if any(meaning.SAYS_CLOSED.search(x) or meaning.APPLICATION_WORDS.search(x) and meaning.dates_in(x, 2000) for x in lines):
        gone.add('round:*')
    return sorted(gone)


def heartbeat(conn, started: datetime, interval: int, model_status: str) -> None:
    """Shows that the scheduler is alive and whether it can process changes."""

    conn.execute("""INSERT INTO worker_heartbeats (name, started_at, seen_at, interval_seconds, model_status)
                    VALUES ('monitoring', %s, now(), %s, %s) ON CONFLICT (name) DO UPDATE SET started_at = EXCLUDED.started_at,
                    seen_at = EXCLUDED.seen_at, interval_seconds = EXCLUDED.interval_seconds, model_status = EXCLUDED.model_status""",
                 (started, interval, model_status))


FAILURE_DETAIL = {
    'source_not_found': 'The official page was not found: it may have been moved or removed. Check the source address.',
    'source_blocked': 'The official site refused the request.',
    'source_refused': 'The site\'s access rules or our safety rules do not allow this address.',
    'source_unavailable': 'The official site could not be reached; the check is retried with increasing delays.',
    'source_rate_limited': 'The official site asked us to slow down; the check is retried later.',
    'source_unreadable': 'The page was fetched but holds too little readable text.',
    'model_unavailable': 'The model service could not be reached; the check is retried.',
    'model_quota': 'The model account has no credit left. Add credit, then retry.',
    'model_not_configured': 'The model service refused the key. Correct it, then retry.',
    'extraction': 'The changed page could not be turned into a complete record.',
}


def run_due(dsn, *, extractor=None, checker=None, fetch=None, audit_root=Path('var/monitoring'),
            force=False, now=None, limit=None, trigger='schedule', reader=None):
    """Recheck every record that is due. Returns {id: outcome}, or None if a dispatcher is already running."""

    results = {}
    with psycopg.connect(dsn, autocommit=True) as conn:
        if not conn.execute('SELECT pg_try_advisory_lock(hashtext(%s))', (DISPATCH_LOCK,)).fetchone()[0]:
            return None
        try:
            conn.execute("""INSERT INTO monitor_state(opportunity_id) SELECT opportunity_id FROM publication_state
                            WHERE assurance='source_checked' ON CONFLICT DO NOTHING""")
            rows = conn.execute(
                """SELECT m.opportunity_id FROM monitor_state m JOIN publication_state p USING (opportunity_id)
                   WHERE p.assurance='source_checked' AND (%s OR m.next_run_at <= %s)
                   ORDER BY m.next_run_at, m.opportunity_id LIMIT %s""",
                (force, now or datetime.now(UTC), limit)).fetchall()
            for (opportunity_id,) in rows:
                try:
                    results[opportunity_id] = monitor(conn, opportunity_id, fetch=fetch, extractor=extractor, checker=checker,
                                                      audit_root=audit_root, force=force, now=now, trigger=trigger, reader=reader)
                except Exception:  # one record's fault must not stop the others
                    log.exception('monitoring %s could not be recorded', opportunity_id)
                    results[opportunity_id] = 'error'
        finally:
            conn.execute('SELECT pg_advisory_unlock(hashtext(%s))', (DISPATCH_LOCK,))
    return results


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
    parser = argparse.ArgumentParser(description='Recheck published records against their official sources.')
    parser.add_argument('opportunity_id', nargs='?', help='one record; every due record when omitted')
    parser.add_argument('--force', action='store_true', help='recheck now even if not due')
    parser.add_argument('--loop', action='store_true', help='keep running and look for due records every --interval seconds')
    parser.add_argument('--interval', type=int, default=900)
    args = parser.parse_args()
    from app.publication.model_pass import configured_pass
    dsn = os.environ['DATABASE_URL']
    started = datetime.now(UTC)
    while True:
        extractor, checker, reader = configured_pass('EXTRACT'), configured_pass('CHECK'), configured_pass('VERIFY')
        try:
            if args.loop:
                with psycopg.connect(dsn, autocommit=True) as conn:
                    heartbeat(conn, started, args.interval, 'configured' if extractor and checker else 'not_configured')
            if args.opportunity_id:
                with psycopg.connect(dsn) as conn:
                    print(args.opportunity_id, monitor(conn, args.opportunity_id, force=args.force, extractor=extractor,
                                                       checker=checker, reader=reader, trigger='manual' if args.force else 'schedule'), flush=True)
            else:
                results = run_due(dsn, extractor=extractor, checker=checker, reader=reader, force=args.force,
                                  trigger='manual' if args.force else 'schedule')
                if results is None:
                    print('another dispatcher is already running', flush=True)
                for name, outcome in (results or {}).items():
                    print(name, outcome, flush=True)
        except psycopg.OperationalError:
            if not args.loop:
                raise
            log.exception('database unavailable; trying again later')
        if not args.loop:
            break
        time.sleep(args.interval)


if __name__ == '__main__':
    main()
