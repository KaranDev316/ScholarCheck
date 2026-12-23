"""Queue, monitoring, operator access and measures, end to end on a real database."""
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.collect.snapshot import FetchFailed, FetchRefused, load_artifact, snapshot_id
from app.config import Settings
from app.ingest.queue import (
    MAX_AUTOMATIC_RETRIES, Candidate, DuplicateCandidate, check_source, claim, load_candidates, process, register, requeue,
)
from app.main import create_app
from app.monitoring.changes import is_material
from app.monitoring.worker import monitor, run_due
from app.operations.actions import DecisionRefused, approve_revision, recheck_record, reject_revision, retry_candidate
from app.operations.metrics import pipeline_metrics
from app.publication.catalogue import export, load
from app.publication.model_pass import ModelQuotaExhausted, ModelUnavailable
from tests.test_evaluation import supported_checker
from tests.test_model_pass import draft, reply, stated

ROOT = Path(__file__).resolve().parents[2]
URL = 'https://nserc-crsng.canada.ca/en/funding-opportunity/example-doctoral-award'
BODY = '''Example Doctoral Award – program
Value
$40,000 per year for up to three years
Applications close 5 February 2027
You must be enrolled in a doctoral program.
Preference may be given to first-year students.
Follow us on social media'''
TEMPLATE = load_artifact(Path(__file__).with_name('page_template.json'))
AWARD = Candidate(id='example-award', name='Example Doctoral Award', provider='Example council', country='CA',
                  official_url=URL, source_name='Example Doctoral Award', study_levels=('doctoral',))
TOKEN = 'operator-token-for-tests-0123456789'


def page(body=BODY, url=URL, when=None):
    snapshot = TEMPLATE.snapshot.model_copy(update={
        'id': snapshot_id(url, body), 'url': type(TEMPLATE.snapshot.url)(url), 'body': body,
        'parser_version': 'html-text/3', 'retrieved_at': when or datetime.now(UTC).replace(microsecond=0)})
    return TEMPLATE.model_copy(update={'snapshot': snapshot})


class Extractor:
    """The real adapter over canned drafts, so compilation is part of the test."""
    model = 'test-extractor'

    def __init__(self, *drafts):
        self.drafts, self.calls, self.last_draft, self.last_metadata = list(drafts or [draft()]), [], None, {}

    def __call__(self, payload):
        import io
        from app.publication.model_pass import ModelPass
        self.calls.append(payload)
        body = self.drafts[min(len(self.calls), len(self.drafts)) - 1]
        if isinstance(body, Exception):
            raise body
        inner = ModelPass(self.model, 'k', transport=lambda *a, **k: io.BytesIO(reply(body)))
        try:
            return inner(payload)
        finally:
            self.last_draft, self.last_metadata = inner.last_draft, inner.last_metadata


def doubting(payload):
    answers = supported_checker(payload)
    answers['adjudications'][0].update(result='unsupported', reason='The page does not say this.', applies_to=None)
    return answers


@pytest.fixture
def conn(test_dsn):
    with psycopg.connect(test_dsn, autocommit=True) as connection:
        yield connection


def approve(conn, name='example-award'):
    """What an operator does after reading the proposal."""
    return approve_revision(conn, conn.execute("SELECT id FROM pending_revisions WHERE opportunity_id = %s AND status = 'ready'", (name,)).fetchone()[0])


def ingest(conn, tmp_path, *, extractor=None, checker=supported_checker, fetch=None, now=None):
    candidate = claim(conn, AWARD.id, now=now)
    assert candidate is not None
    return process(conn, candidate, extractor or Extractor(), checker, fetch=fetch or (lambda url: page()),
                   audit_root=tmp_path / 'ingest', now=now)


def row(conn, columns, table='candidates', key='id', name='example-award'):
    return conn.execute(f'SELECT {columns} FROM {table} WHERE {key} = %s', (name,)).fetchone()


# ------------------------------------------------------------- registration
def test_registration_is_idempotent_and_refuses_duplicates(conn):
    assert register(conn, AWARD) and not register(conn, AWARD)
    same_page = Candidate(**{**AWARD.__dict__, 'id': 'other-id', 'name': 'The Example Doctoral  Award',
                             'official_url': URL.replace('https://', 'https://www.') + '/?utm_source=x'})
    other_page = Candidate(**{**AWARD.__dict__, 'id': 'third-id', 'official_url': URL + '-2'})
    for twin in (same_page, other_page):
        with pytest.raises(DuplicateCandidate):
            register(conn, twin)
    assert register(conn, Candidate(**{**AWARD.__dict__, 'id': 'sibling-award', 'name': "Example Master's Award"}))
    assert conn.execute('SELECT count(*) FROM candidates').fetchone()[0] == 2


@pytest.mark.parametrize('url', ['https://scholarship-portal.example/award', 'http://127.0.0.1/', 'file:///etc/passwd',
                                 'https://user:pw@nserc-crsng.canada.ca/x'])
def test_only_safe_official_addresses_are_registered(conn, url):
    with pytest.raises(ValueError):
        register(conn, Candidate(**{**AWARD.__dict__, 'official_url': url}))


def test_the_shipped_register_is_valid_and_free_of_duplicates(conn):
    candidates = load_candidates(ROOT / 'content/candidates.json')
    assert len(candidates) >= 30 and all(register(conn, c) for c in candidates)


# --------------------------------------------------------------- processing
def test_a_supported_candidate_waits_for_approval_then_is_published_and_scheduled(conn, tmp_path):
    register(conn, AWARD)
    assert ingest(conn, tmp_path) == 'ready'
    assert row(conn, 'state, evidence_status') == ('ready', 'sufficient')
    assert conn.execute('SELECT count(*) FROM opportunities').fetchone()[0] == 0 and claim(conn, AWARD.id) is None
    assert approve(conn) == 1
    assert row(conn, 'state, source_status, evidence_status, attempts, lease_until') == ('published', 'accessible', 'sufficient', 1, None)
    assert row(conn, 'next_run_at > now()', 'monitor_state', 'opportunity_id') == (True,)
    assert claim(conn, AWARD.id) is None and not requeue(conn, AWARD.id)


def test_two_workers_never_take_the_same_candidate(conn, test_dsn):
    register(conn, AWARD)
    assert claim(conn).id == AWARD.id
    with psycopg.connect(test_dsn, autocommit=True) as other:
        assert claim(other) is None
        assert claim(other, now=datetime.now(UTC) + timedelta(hours=1)).id == AWARD.id  # a crashed worker's lease ends


def test_an_unsupported_claim_is_repaired_from_the_source_then_checked_again(conn, tmp_path):
    register(conn, AWARD)
    verdicts = iter([doubting, supported_checker])
    extractor = Extractor()
    assert ingest(conn, tmp_path, extractor=extractor, checker=lambda p: next(verdicts)(p)) == 'ready'
    assert any('The page does not say this' in p for p in extractor.calls[1]['problems'])
    assert row(conn, 'first_extraction_ok, first_decision, outcome, model_retries', 'candidate_attempts', 'candidate_id') == (True, 'hold', 'ready', 1)


def test_a_claim_that_stays_unsupported_is_held_with_its_reason_and_read_again_later(conn, tmp_path):
    register(conn, AWARD)
    assert ingest(conn, tmp_path, checker=doubting) == 'on_hold'
    state, category, reason, next_at = row(conn, 'state, failure_category, failure_reason, next_attempt_at')
    assert (state, category) == ('on_hold', 'unsupported_claim') and timedelta(days=6) < next_at - datetime.now(UTC) < timedelta(days=8) and 'The page does not say this' in reason
    assert conn.execute('SELECT count(*) FROM opportunities').fetchone()[0] == 0
    assert row(conn, 'proposal IS NOT NULL', 'candidate_attempts', 'candidate_id') == (True,)
    assert claim(conn) is None
    assert retry_candidate(conn, AWARD.id) and ingest(conn, tmp_path) == 'ready'
    assert conn.execute('SELECT trigger FROM candidate_attempts ORDER BY number').fetchall() == [('queue',), ('operator',)]


def test_an_unusable_repair_keeps_the_first_decision(conn, tmp_path):
    register(conn, AWARD)
    bad = draft(summary=stated('Text', 99))
    assert ingest(conn, tmp_path, extractor=Extractor(draft(), bad, bad), checker=doubting) == 'on_hold'
    assert row(conn, 'failure_category')[0] == 'unsupported_claim'


def test_a_page_that_does_not_name_the_award_is_held(conn, tmp_path):
    register(conn, AWARD)
    assert ingest(conn, tmp_path, fetch=lambda url: page('Page moved. ' * 40)) == 'on_hold'
    assert 'does not name' in row(conn, 'failure_reason')[0]


def test_transient_failures_back_off_then_wait_for_days(conn, tmp_path):
    register(conn, AWARD)
    def down(url):
        raise FetchFailed('timed out', kind='unavailable')
    now, waits = datetime.now(UTC), []
    for _ in range(MAX_AUTOMATIC_RETRIES + 1):
        assert ingest(conn, tmp_path, fetch=down, now=now) == 'failed'
        due = row(conn, 'next_attempt_at')[0]
        assert claim(conn, AWARD.id, now=due - timedelta(minutes=1)) is None
        waits.append(due - now)
        now = due
    assert waits == [*(timedelta(hours=h) for h in (1, 2, 4, 8)), timedelta(days=7)]
    assert row(conn, 'source_status') == ('unavailable',)


@pytest.mark.parametrize('error,category,status', [
    (FetchFailed('gone', kind='not_found'), 'source_not_found', 'not_found'),
    (FetchRefused('robots'), 'source_refused', 'blocked')])
def test_lasting_source_failures_are_tried_again_after_days_not_hours(conn, tmp_path, error, category, status):
    register(conn, AWARD)
    def fail(url):
        raise error
    now, waits = datetime.now(UTC), []
    for _ in range(4):
        assert ingest(conn, tmp_path, fetch=fail, now=now) == 'failed'
        waits.append((row(conn, 'next_attempt_at')[0] - now).days)
        now = row(conn, 'next_attempt_at')[0]
    assert row(conn, 'failure_category, source_status') == (category, status) and waits == [7, 30, 90, 90]


def test_running_out_of_credit_is_named_and_tried_again_the_same_day(conn, tmp_path):
    register(conn, AWARD)
    assert ingest(conn, tmp_path, extractor=Extractor(ModelQuotaExhausted('no credit'))) == 'failed'
    category, due, source = row(conn, 'failure_category, next_attempt_at, source_status')
    assert (category, source) == ('model_quota', 'accessible') and due - datetime.now(UTC) < timedelta(hours=7)


def test_a_source_can_be_checked_without_a_model(conn, tmp_path):
    register(conn, AWARD)
    assert check_source(conn, AWARD, fetch=lambda _: page(), audit_root=tmp_path) == ('accessible', None)
    assert check_source(conn, AWARD, fetch=lambda _: page('Moved. ' * 80), audit_root=tmp_path)[0] == 'unreadable'
    def gone(_):
        raise FetchFailed('404', kind='not_found')
    assert check_source(conn, AWARD, fetch=gone, audit_root=tmp_path)[0] == 'not_found'
    assert row(conn, 'state, attempts, source_status') == ('queued', 0, 'not_found')
    check_source(conn, AWARD, fetch=lambda _: page(), audit_root=tmp_path)
    assert [s['count'] for s in pipeline_metrics(conn)['funnel']] == [1, 1, 0, 0]


# --------------------------------------------------------------- monitoring
@pytest.fixture
def live(conn, tmp_path):
    register(conn, AWARD)
    assert ingest(conn, tmp_path) == 'ready' and approve(conn) == 1
    return conn


def recheck(conn, tmp_path, body=BODY, url=URL, **options):
    return monitor(conn, AWARD.id, fetch=lambda _: page(body, url, datetime.now(UTC)), audit_root=tmp_path / 'monitor', force=True, **options)


def published(conn):
    return row(conn, 'revision, assurance, freshness', 'publication_state', 'opportunity_id')


def test_unchanged_and_immaterial_rechecks_succeed_without_a_revision(live, tmp_path):
    assert recheck(live, tmp_path) == 'unchanged'
    assert recheck(live, tmp_path, BODY.replace('Follow us on social media', 'Find us on the web')) == 'immaterial'
    assert published(live) == (1, 'source_checked', 'current')
    assert row(live, 'last_success_at IS NOT NULL, last_outcome', 'monitor_state', 'opportunity_id') == (True, 'immaterial')


@pytest.mark.parametrize('new', [
    BODY.replace('5 February 2027', '12 March 2027'), BODY.replace('$40,000', '$45,000'),
    BODY + '\nApplications are now closed.', BODY + '\nOnly Canadian citizens may apply.',
    BODY.replace('doctoral program', "master's program"), BODY + '\nThis award has been discontinued.'])
def test_deadline_funding_status_and_eligibility_changes_are_material(new):
    old = page().snapshot
    assert is_material(old, page(new).snapshot, ['$40,000 per year for up to three years'])


def test_reordering_or_rewording_unrelated_text_is_not_material():
    lines = BODY.split('\n')
    assert not is_material(page().snapshot, page('\n'.join([lines[-1], *lines[:-1]])).snapshot, [lines[2]])


def test_a_supported_deadline_change_is_published_only_when_an_operator_approves(live, tmp_path):
    changed = draft(rounds=[{**draft()['rounds'][0], 'deadline': stated('12 March 2027', 3)}])
    body = BODY.replace('5 February 2027', '12 March 2027')
    assert recheck(live, tmp_path, body, extractor=Extractor(changed), checker=supported_checker) == 'held'
    assert published(live) == (1, 'source_checked', 'needs_recheck')
    changes = row(live, 'changes', 'pending_revisions', 'status', 'ready')[0]
    assert [c['field'] for c in changes] == ['deadlines'] and '12 March 2027' in changes[0]['after'][0]
    assert approve(live) == 2
    assert row(live, 'origin, action_id IS NOT NULL', 'revision_provenance', 'revision', 2) == ('operator_approved', True)
    assert published(live) == (2, 'source_checked', 'current')
    assert live.execute('SELECT count(*) FROM opportunity_revisions').fetchone()[0] == 2
    assert recheck(live, tmp_path, body) == 'unchanged' and published(live)[0] == 2


def test_an_unsupported_change_is_held_and_never_overwrites(live, tmp_path):
    before = live.execute('SELECT payload FROM opportunity_revisions').fetchall()
    body = BODY.replace('$40,000', '$45,000')
    assert recheck(live, tmp_path, body, extractor=Extractor(), checker=doubting) == 'held'
    assert published(live) == (1, 'source_checked', 'needs_recheck')
    assert live.execute('SELECT payload FROM opportunity_revisions').fetchall() == before
    held = live.execute("SELECT reasons, category FROM monitor_runs WHERE outcome = 'held'").fetchone()
    assert held[0] and held[1]


def test_the_same_held_change_is_read_again_only_once_a_week(live, tmp_path):
    body, extractor = BODY.replace('$40,000', '$45,000'), Extractor()
    outcome = lambda: monitor(live, AWARD.id, fetch=lambda _: page(body), extractor=extractor, checker=doubting,
                              audit_root=tmp_path / 'm', now=datetime.now(UTC) + timedelta(days=len(extractor.calls) + 2 + seen))
    counts = []
    for seen in range(0, 60, 10):
        assert outcome() == 'held'
        counts.append(len(extractor.calls))
    assert counts[-1] == counts[2]
    assert row(live, 'last_category', 'monitor_state', 'opportunity_id')[0] == 'unresolved_change'


@pytest.mark.parametrize('kind', ['unavailable', 'not_found', 'blocked'])
def test_a_failed_fetch_changes_nothing_students_see(live, tmp_path, kind):
    def fail(_):
        raise FetchFailed('no page', kind=kind)
    now, gaps = datetime.now(UTC), []
    for _ in range(7):
        assert monitor(live, AWARD.id, fetch=fail, audit_root=tmp_path / 'm', force=True, now=now) == 'failed'
        gaps.append((row(live, 'next_run_at', 'monitor_state', 'opportunity_id')[0] - now).total_seconds() / 3600)
    assert gaps == [2, 4, 8, 16, 24, 24, 24]
    assert published(live) == (1, 'source_checked', 'stale')
    assert row(live, 'last_category', 'monitor_state', 'opportunity_id')[0] == f'source_{kind}'
    assert recheck(live, tmp_path) == 'unchanged' and published(live)[2] == 'current'


def test_a_moved_page_is_rechecked_and_its_links_follow(live, tmp_path):
    new = URL + '-2027'
    assert recheck(live, tmp_path, url=new, extractor=Extractor(), checker=supported_checker) == 'held'
    assert approve(live) == 2
    links = live.execute('SELECT payload->%s FROM opportunity_revisions WHERE revision = 2', ('links',)).fetchone()[0]
    assert set(links.values()) == {new}


CHANGED = BODY.replace('5 February 2027', '12 March 2027')
CHANGED_DRAFT = draft(rounds=[{**draft()['rounds'][0], 'deadline': stated('12 March 2027', 3)}])


@pytest.mark.parametrize('extractor', [None, Extractor(ModelUnavailable('down')), Extractor(ModelQuotaExhausted('no credit'))])
def test_a_change_found_without_the_model_is_kept_and_read_when_it_returns(live, tmp_path, extractor):
    now = datetime.now(UTC)
    for day in range(6):  # far more tries than a refused change gets
        assert monitor(live, AWARD.id, fetch=lambda _: page(CHANGED), extractor=extractor, checker=extractor and supported_checker,
                       audit_root=tmp_path / 'm', now=now + timedelta(days=day + 2)) == 'held'
    saved = live.execute("SELECT status, waiting_for, changed_lines FROM pending_revisions WHERE kind = 'change'").fetchall()
    assert len(saved) == 1 and saved[0][:2] == ('detected', 'extraction') and any('12 March 2027' in line for line in saved[0][2])
    assert published(live) == (1, 'source_checked', 'needs_recheck')
    assert row(live, 'held_attempts, failures', 'monitor_state', 'opportunity_id') == (0, 0)
    assert monitor(live, AWARD.id, fetch=lambda _: page(CHANGED), extractor=Extractor(CHANGED_DRAFT), checker=supported_checker,
                   audit_root=tmp_path / 'm', now=now + timedelta(days=20)) == 'held'
    assert row(live, 'last_category', 'monitor_state', 'opportunity_id')[0] == 'ready' and approve(live) == 2


def test_a_waiting_change_is_neither_lost_nor_processed_twice(live, tmp_path):
    extractor = Extractor(CHANGED_DRAFT)
    check = lambda days, body=CHANGED: monitor(live, AWARD.id, fetch=lambda _: page(body), extractor=extractor, checker=supported_checker,
                                               audit_root=tmp_path / 'm', now=datetime.now(UTC) + timedelta(days=days))
    assert check(2) == 'held' and check(4) == 'held' and check(6) == 'held'
    assert len(extractor.calls) == 1 and live.execute('SELECT count(*) FROM pending_revisions').fetchone()[0] == 2  # the new scholarship, and this
    assert check(8, BODY) == 'unchanged'  # the provider took the change back
    assert row(live, 'status', 'pending_revisions', 'kind', 'change')[0] == 'resolved'
    assert published(live) == (1, 'source_checked', 'current')


def test_a_rejected_change_is_not_proposed_again_until_the_page_changes(live, tmp_path):
    extractor = Extractor(CHANGED_DRAFT)
    check = lambda days, body: monitor(live, AWARD.id, fetch=lambda _: page(body), extractor=extractor, checker=supported_checker,
                                       audit_root=tmp_path / 'm', now=datetime.now(UTC) + timedelta(days=days))
    assert check(2, CHANGED) == 'held'
    waiting = live.execute("SELECT id FROM pending_revisions WHERE status = 'ready'").fetchone()[0]
    with pytest.raises(DecisionRefused):
        reject_revision(live, waiting, ' ')
    reject_revision(live, waiting, 'This date belongs to another award.')
    assert check(4, CHANGED) == 'held' and len(extractor.calls) == 1
    assert row(live, 'last_category', 'monitor_state', 'opportunity_id')[0] == 'change_rejected'
    assert check(6, CHANGED + '\nApplications close early.') == 'held' and len(extractor.calls) > 1
    with pytest.raises(DecisionRefused):
        approve_revision(live, waiting)
    assert published(live)[0] == 1


def test_an_approval_cannot_pass_what_the_evidence_rules_refuse(live, tmp_path):
    assert recheck(live, tmp_path, CHANGED, extractor=Extractor(CHANGED_DRAFT), checker=supported_checker) == 'held'
    live.execute("UPDATE pending_revisions SET record = jsonb_set(record, '{summary}', '\"Everyone gets $90,000.\"') WHERE status = 'ready'")
    with pytest.raises(DecisionRefused, match='evidence rules refuse'):
        approve(live)
    assert published(live)[0] == 1 and live.execute("SELECT count(*) FROM operator_actions WHERE action = 'approve_revision'").fetchone()[0] == 1
    assert row(live, 'status', 'pending_revisions', 'kind', 'change')[0] == 'ready'


def test_no_caller_can_publish_a_new_record_without_a_recorded_approval(conn, tmp_path):
    from uuid import uuid4
    from app.domain.models import Opportunity
    from app.publication.approval import NotReleased, Authority
    from app.publication.contracts import ValidationReport
    from app.publication.store import publish, read_snapshot
    register(conn, AWARD)
    ingest(conn, tmp_path)
    record, report, ids = conn.execute('SELECT record, report, snapshot_ids FROM pending_revisions').fetchone()
    parts = Opportunity.model_validate(record), ValidationReport.model_validate(report), [read_snapshot(conn, i) for i in ids]
    with pytest.raises(NotReleased):
        publish(conn, *parts)
    for claimed in (Authority('operator_approved'), Authority('operator_approved', uuid4()), Authority('rules_revalidated')):
        with pytest.raises(ValueError):
            publish(conn, *parts, authority=claimed)
    assert conn.execute('SELECT count(*) FROM opportunities').fetchone()[0] == 0


def test_renewed_evidence_for_the_same_facts_needs_no_approval(live, tmp_path):
    body = BODY + '\nThe award office is open on weekdays.'
    assert recheck(live, tmp_path, body, extractor=Extractor(), checker=supported_checker) == 'published'
    assert published(live) == (2, 'source_checked', 'current')
    assert row(live, 'origin', 'revision_provenance', 'revision', 2)[0] == 'automatic'


def test_newer_rules_are_applied_to_saved_evidence_without_renewing_its_date(live):
    from app.publication.policy import POLICY_VERSION
    from app.publication.revalidate import revalidate
    checked = row(live, 'source_checked_at', 'publication_state', 'opportunity_id')[0]
    live.execute("UPDATE publication_state SET validation_policy_version = 's01.publication.6'")
    assert revalidate(live) == {AWARD.id: []} and revalidate(live) == {}
    assert row(live, 'validation_policy_version, source_checked_at', 'publication_state', 'opportunity_id') == (POLICY_VERSION, checked)


@pytest.mark.parametrize('refused', [False, True])
def test_newer_rules_never_push_a_waiting_proposal_aside(live, tmp_path, monkeypatch, refused):
    import app.publication.gates as gates
    from app.publication.revalidate import revalidate
    changed = draft(rounds=[{**draft()['rounds'][0], 'deadline': stated('12 March 2027', 3)}])
    body = BODY.replace('5 February 2027', '12 March 2027')
    assert recheck(live, tmp_path, body, extractor=Extractor(changed), checker=supported_checker) == 'held'
    waiting = row(live, 'id', 'pending_revisions', 'status', 'ready')[0]
    live.execute("UPDATE pending_revisions SET report = jsonb_set(report, '{policy_version}', '\"s01.publication.6\"')")
    live.execute("UPDATE publication_state SET validation_policy_version = 's01.publication.6'")
    if refused:
        monkeypatch.setattr(gates, 'semantic_problems', lambda *_: ['the loan is conditional'])
    assert revalidate(live) == {} and published(live)[0] == 1
    assert live.execute("SELECT id, status FROM pending_revisions WHERE status <> 'approved'").fetchall() == [(waiting, 'held' if refused else 'ready')]
    if not refused:
        assert approve(live) == 2


def test_a_published_record_that_newer_rules_refuse_stays_public_and_is_queued(live, monkeypatch):
    import app.publication.gates as gates
    from app.publication.revalidate import revalidate
    live.execute("UPDATE publication_state SET validation_policy_version = 's01.publication.6'")
    monkeypatch.setattr(gates, 'semantic_problems', lambda *_: ['the loan is conditional'])
    assert revalidate(live) == {AWARD.id: ['the loan is conditional']}
    assert published(live) == (1, 'source_checked', 'needs_recheck')
    assert row(live, 'reasons', 'pending_revisions', 'status', 'held')[0] == ['the loan is conditional']


def test_students_are_told_when_the_page_changed_or_could_not_be_read(live, client, tmp_path):
    shown = lambda: client.get(f'/api/v1/opportunities/{AWARD.id}').json()['sourceCheck']['result']
    assert shown() == 'matches'
    recheck(live, tmp_path, CHANGED)
    assert shown() == 'changed'
    def fail(_):
        raise FetchFailed('no page', kind='blocked')
    monitor(live, AWARD.id, fetch=fail, audit_root=tmp_path / 'm', force=True)
    assert shown() == 'unconfirmed'
    live.execute("UPDATE publication_state SET freshness = 'needs_recheck'")
    live.execute("UPDATE monitor_state SET last_outcome = 'unchanged'")
    assert shown() == 'under_review'
    recheck(live, tmp_path)
    assert shown() == 'matches'


def test_an_operator_decides_through_the_api(live, client, tmp_path):
    recheck(live, tmp_path, CHANGED, extractor=Extractor(CHANGED_DRAFT), checker=supported_checker)
    assert client.get('/api/v1/operations/pending').status_code == 401
    item = client.get('/api/v1/operations/pending', headers=HEADERS).json()['pending'][0]
    assert item['status'] == 'ready' and item['sources'] == [URL]
    path = f"/api/v1/operations/pending/{item['id']}"
    assert client.post(path + '/approve').status_code == 401
    assert client.post(path + '/reject', headers=HEADERS, json={'note': ''}).status_code == 422
    assert client.post(path + '/approve', headers=HEADERS).json()['revision'] == 2
    assert client.post(path + '/approve', headers=HEADERS).status_code == 409


def test_health_says_when_nothing_is_being_checked_or_read(live, tmp_path):
    from app.monitoring.worker import heartbeat
    problems = lambda: ' '.join(pipeline_metrics(live)['health']['problems'])
    assert 'not running' in problems()
    heartbeat(live, datetime.now(UTC), 900, 'not_configured')
    assert 'not running' not in problems() and 'No model key' in problems()
    recheck(live, tmp_path, CHANGED)
    assert pipeline_metrics(live)['pending']['waiting_for_model'] == 1
    heartbeat(live, datetime.now(UTC), 900, 'configured')
    recheck(live, tmp_path, CHANGED, extractor=Extractor(ModelQuotaExhausted('no credit')), checker=supported_checker)
    assert 'ran out of credit' in problems()
    # A later check that did reach the model ends the warning.
    recheck(live, tmp_path, CHANGED, extractor=Extractor(), checker=supported_checker)
    assert 'ran out of credit' not in problems()
    assert pipeline_metrics(live, now=datetime.now(UTC) + timedelta(days=5))['health']['scheduler_running'] is False


def test_new_rules_without_a_model_do_not_make_an_unchanged_source_look_stale(live, tmp_path):
    live.execute("UPDATE publication_state SET validation_policy_version = 's01.publication.3'")
    assert recheck(live, tmp_path, extractor=Extractor(ModelQuotaExhausted('no credit')), checker=supported_checker) == 'unchanged'
    assert row(live, 'last_category, last_success_at IS NOT NULL', 'monitor_state', 'opportunity_id') == ('rules_changed', True)
    assert published(live) == (1, 'source_checked', 'needs_recheck')


def test_the_dispatcher_covers_every_record_once_and_cannot_overlap(live, test_dsn, tmp_path):
    live.execute('DELETE FROM monitor_state')  # a record from before scheduling existed
    calls = []
    def fetch(url):
        calls.append(url)
        assert run_due(test_dsn, fetch=lambda _: page(), audit_root=tmp_path / 'm', force=True) is None
        return page()
    assert run_due(test_dsn, fetch=fetch, audit_root=tmp_path / 'm', force=True) == {AWARD.id: 'unchanged'}
    assert run_due(test_dsn, fetch=fetch, audit_root=tmp_path / 'm') == {}
    assert len(calls) == 1


# ------------------------------------------------- operator access, measures
@pytest.fixture
def client(test_dsn):
    settings = Settings('test', ('http://localhost:5173',), test_dsn, operator_token=TOKEN)
    with TestClient(create_app(settings)) as test_client:
        yield test_client


HEADERS = {'Authorization': f'Bearer {TOKEN}'}


def test_operator_pages_are_closed_without_a_configured_and_correct_token(test_dsn, client):
    with TestClient(create_app(Settings('test', (), test_dsn))) as closed:
        assert closed.get('/api/v1/operations/overview', headers=HEADERS).status_code == 404
    assert client.get('/api/v1/operations/overview').status_code == 401
    assert client.post('/api/v1/operations/candidates/x/retry').status_code == 401
    for _ in range(9):
        client.get('/api/v1/operations/overview', headers={'Authorization': 'Bearer wrong'})
    assert client.get('/api/v1/operations/overview', headers={'Authorization': 'Bearer wrong'}).status_code == 429
    good = client.get('/api/v1/operations/overview', headers=HEADERS)
    assert good.status_code == 200 and good.headers['cache-control'] == 'no-store'
    assert TOKEN not in repr(client.app.state.settings)


def test_failures_are_visible_and_an_operator_can_retry_but_not_publish(conn, client, tmp_path):
    register(conn, AWARD)
    ingest(conn, tmp_path, checker=doubting)
    listed = client.get('/api/v1/operations/candidates', headers=HEADERS).json()['candidates'][0]
    assert listed['state'] == 'on_hold' and 'The page does not say this' in listed['failure_reason']
    history = client.get(f'/api/v1/operations/candidates/{AWARD.id}', headers=HEADERS).json()['attempts']
    assert history[0]['proposal']['opportunity']['id'] == AWARD.id
    path = f'/api/v1/operations/candidates/{AWARD.id}/retry'
    assert client.post(path, headers=HEADERS).status_code == 202
    assert client.post(path, headers=HEADERS).status_code == 409
    assert row(conn, 'state')[0] == 'queued' and conn.execute('SELECT count(*) FROM opportunities').fetchone()[0] == 0
    assert client.get('/api/v1/opportunities').json()['total'] == 0


def test_an_operator_recheck_makes_the_record_due(live, client):
    assert client.post(f'/api/v1/operations/records/{AWARD.id}/recheck', headers=HEADERS).status_code == 202
    assert row(live, 'next_run_at <= now()', 'monitor_state', 'opportunity_id')[0]
    assert client.post('/api/v1/operations/records/unknown/recheck', headers=HEADERS).status_code == 409
    record = client.get('/api/v1/operations/records', headers=HEADERS).json()['records'][0]
    assert record['id'] == AWARD.id and record['stale'] is False
    assert client.get(f'/api/v1/operations/records/{AWARD.id}', headers=HEADERS).json()['revisions'][0]['revision'] == 1


def test_measures_come_from_stored_attempts_with_honest_denominators(conn, client, tmp_path):
    empty = pipeline_metrics(conn)
    assert empty['extraction']['first_publication'] == {'count': 0, 'total': 0, 'percent': None}
    register(conn, AWARD)
    register(conn, Candidate(**{**AWARD.__dict__, 'id': 'waiting-award', 'name': 'Waiting Award'}))
    def down(_):
        raise FetchFailed('timed out', kind='unavailable')
    now = datetime.now(UTC)
    ingest(conn, tmp_path, fetch=down, now=now)
    retry_candidate(conn, AWARD.id)
    verdicts = iter([doubting, supported_checker])
    ingest(conn, tmp_path, checker=lambda p: next(verdicts)(p))
    approve(conn)
    recheck(conn, tmp_path)
    measures = client.get('/api/v1/operations/overview', headers=HEADERS).json()
    assert [s['count'] for s in measures['funnel']] == [2, 1, 1, 1]
    extraction = measures['extraction']
    # The outage is a fetch failure, not a failed first extraction.
    assert (extraction['first_publication']['count'], extraction['first_publication']['total']) == (0, 1)
    assert extraction['publication_after_retry']['percent'] == 100.0
    assert (extraction['fetch_failed']['count'], extraction['fetch_failed']['total']) == (1, 2)
    assert measures['catalogue']['published'] == 1 and measures['catalogue']['rechecked']['percent'] == 100.0
    assert measures['catalogue']['by_level'] == {'PhD': 1} and measures['operator_actions'] == {'retry_candidate': 1, 'approve_revision': 1}


def test_an_exported_catalogue_loads_through_the_gate(live, tmp_path, monkeypatch):
    from app.publication.evidence_files import EvidenceMissing
    from app.publication.gates import PublicationBlocked
    monkeypatch.setenv('SCHOLARCHECK_EVIDENCE_DIR', str(tmp_path / 'evidence'))
    assert export(live, tmp_path / 'packs') == [AWARD.id]
    live.execute('TRUNCATE opportunities, candidates CASCADE')
    live.execute('ALTER TABLE opportunity_revisions DISABLE TRIGGER ALL')
    assert load(live, tmp_path / 'packs') == [AWARD.id] and load(live, tmp_path / 'packs') == []
    path = tmp_path / 'packs' / f'{AWARD.id}.json'
    pack = json.loads(path.read_text())
    # The repository file holds provenance only; the page is in controlled storage.
    assert 'body' not in pack['sources'][0] and len(pack['sources'][0]['text_sha256']) == 64
    page = next((tmp_path / 'evidence/pages').glob('*.json'))
    kept = page.read_text()
    live.execute('TRUNCATE opportunities CASCADE')
    page.write_text(kept.replace('doctoral', 'bachelor', 1))
    with pytest.raises(EvidenceMissing, match='fingerprint'):
        load(live, tmp_path / 'packs')
    page.unlink()
    with pytest.raises(EvidenceMissing, match='Restore'):
        load(live, tmp_path / 'packs')
    page.write_text(kept)
    pack['record']['summary'] = 'Everyone gets $90,000.'
    path.write_text(json.dumps(pack))
    live.execute('TRUNCATE opportunities CASCADE')
    with pytest.raises(PublicationBlocked):
        load(live, tmp_path / 'packs')
    # One refused record is reported and left out; it does not stop the rest.
    refused = {}
    assert load(live, tmp_path / 'packs', refused=refused) == [] and refused[AWARD.id]
    assert live.execute('SELECT count(*) FROM publication_state').fetchone()[0] == 0


def test_the_schema_can_be_applied_again_without_losing_data(live):
    from app.storage.opportunities import create_schema
    create_schema(live)
    assert published(live)[0] == 1 and row(live, 'state')[0] == 'published'


@pytest.mark.parametrize('text,expected', [
    ('10 September 2027', '2027-09-10'), ('February 1, 2027', '2027-02-01'), ('Friday, 06 November 2026', '2026-11-06'),
    ('1 December 2026 before 5:00 pm PT', '2026-12-01'), ('Likely in December 2026', None), ('31 August', None),
    ('Likely 1 March 2027', None), ('1 March 2027 or 1 September 2027', None), (None, None)])
def test_only_one_complete_firm_date_becomes_a_fixed_deadline(text, expected):
    from app.models.public import _parse_iso_deadline
    assert _parse_iso_deadline(text) == expected


def test_loading_an_empty_catalogue_is_an_error_not_a_quiet_success(conn, tmp_path):
    from app.publication.catalogue import load
    with pytest.raises(SystemExit, match='No checked records'):
        load(conn, tmp_path)


def test_students_see_partial_support_and_a_tentative_date_in_the_providers_words(conn, tmp_path):
    from app.models.public import _derive_deadline, public_record
    register(conn, AWARD)
    assert ingest(conn, tmp_path) == 'ready' and approve(conn) == 1
    record, report = conn.execute('SELECT payload, report FROM opportunity_revisions').fetchone()
    from app.domain.models import Opportunity
    from app.publication.contracts import ValidationReport
    record, report = Opportunity.model_validate(record), ValidationReport.model_validate(report)
    component = record.funding_components[0]
    aid = type(component).model_validate({**component.model_dump(mode='json'), 'kind': 'tuition', 'description': 'Up to $3,200 per year.'})
    shown = public_record(record.model_copy(update={'funding_components': (aid,)}), report, datetime.now(UTC))
    assert (shown.coverage.tuition.state, shown.coverage.tuition.detail) == ('partial', 'Up to $3,200 per year.')
    assert shown.funding_type == 'Partial funding' and shown.coverage.flights.state == 'unspecified'
    tentative = shown.rounds[0].model_copy(update={'date_as_published': 'Likely in December 2026'})
    deadline = _derive_deadline(record, [tentative])
    assert deadline.date is None and 'Likely in December 2026' in deadline.note


def test_two_workers_reading_one_page_share_its_snapshot(conn, test_dsn):
    from app.ingest.queue import retained
    first, second = page().snapshot, page().snapshot
    second = second.model_copy(update={'retrieved_at': first.retrieved_at + timedelta(seconds=1)})
    with psycopg.connect(test_dsn, autocommit=True) as other:
        conn.commit()
        kept = retained(other, first)
    assert retained(conn, second) == kept and kept.retrieved_at == first.retrieved_at


@pytest.mark.parametrize('intake,started', [
    ('fall 2026', 'fall 2026'), ('Fall 2099', None), ('September 2025', 'September 2025'), ('each year', None),
    ('Fall 2024 or fall 2099', None), ('Winter 2020', None)])
def test_an_entry_term_that_has_begun_is_recognised_without_guessing(intake, started):
    from app.models.public import _started_entry
    assert _started_entry(intake) == started
