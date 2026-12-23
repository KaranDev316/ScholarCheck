"""The platform finds, verifies, corrects, publishes and recovers without a person."""
import io
import json
from datetime import UTC, date, datetime, timedelta

import pytest

from app.autopilot import ingest_due, run_round, tokens_today
from app.collect.links import page_links, rank_links
from app.collect.pdf import UnreadablePdf, pdf_text
from app.collect.snapshot import FetchFailed, Fetched, snapshot_from
from app.ingest.discover import discover, names_award
from app.ingest.queue import register
from app.models.public import public_record
from app.monitoring.worker import HIDE_AFTER, monitor
from app.publication import release
from app.publication.assurance import findings
from app.publication.policy import APPROVED_SOURCE_HOSTS, is_approved_source
from app.publication.release import pause, release_ready, reliability
from app.publication.second_reading import second_findings
from tests.test_evaluation import supported_checker
from tests.test_model_pass import draft, silent, stated
from tests.test_operations import AWARD, BODY, URL, Extractor, conn, doubting, ingest, page, row  # noqa: F401


# ------------------------------------------------------------ known mistakes
def judge(body=BODY, today=date(2026, 12, 23), **changes):
    """The independent reading of a compiled record, as the pipeline calls it."""

    from app.publication.candidate import ExtractionProposal, extract_candidate
    from app.publication.evidence_check import Adjudication, check_candidate
    from app.publication.contracts import OmissionCheck
    snapshot = page(body).snapshot
    raw = Extractor(draft(**changes))({'task': 'extract', 'snapshots': [snapshot.model_dump(mode='json')], 'identity': AWARD.identity})
    candidate = extract_candidate(ExtractionProposal.model_validate(raw), {snapshot.id: snapshot})
    answers = supported_checker({'candidate': candidate.model_dump(mode='json')})
    report = check_candidate(candidate, [Adjudication.model_validate(a) for a in answers['adjudications']], checked_at=datetime.now(UTC),
                             omissions=[OmissionCheck.model_validate(o) for o in answers['omissions']])
    return candidate.opportunity, report, {snapshot.id: snapshot}, [f.code for f in findings(candidate.opportunity, report, {snapshot.id: snapshot}, today)]


def test_a_sound_record_has_no_findings():
    assert judge()[3] == []


@pytest.mark.parametrize('body, changes, code', [
    pytest.param(BODY.replace('Applications close 5 February 2027', 'Concurso concluido'), {'rounds': []}, 'closed_not_shown', id='beca-generacion-del-bicentenario'),
    pytest.param(BODY.replace('Applications close 5 February 2027', 'At the moment the application for the scholarship programme is closed.'), {'rounds': []}, 'closed_not_shown', id='christian-young-people'),
    pytest.param(BODY.replace('Applications close 5 February 2027', 'Applications must be submitted by 9 March 2027. Deadline for applications: 9 March 2027'), {'rounds': []}, 'missed_deadline', id='adelaide'),
    pytest.param(BODY.replace('doctoral program', 'postgraduate program').replace('Doctoral', 'Postgraduate'), {}, 'level_not_named', id='australia-awards'),
    pytest.param(BODY + '\nScholars are required to return to their home country after the award.', {}, 'return_duty', id='joint-japan-world-bank'),
    pytest.param(BODY + '\nThere is a service commitment of one year for each year of funding.', {}, 'service_duty', id='smart'),
    pytest.param(BODY + '\nExample Scholarship-for-Service Program\n91% of scholars completed service commitments', {'summary': stated('A scholarship-for-service with guaranteed employment.', 0)}, 'service_duty', id='smart-name-only'),
])
def test_the_mistakes_the_old_checker_approved_are_found(body, changes, code):
    if changes.get('rounds') == []:
        changes = {'rounds': [{**draft()['rounds'][0], 'label': stated('Applications', 0), 'deadline': silent(), 'stage': silent()}]}
    if code == 'level_not_named':
        body = body.replace('Example Postgraduate Award', 'Example Award')
    assert code in judge(body, **changes)[3]


def test_a_record_that_says_nothing_about_the_money_needs_another_page():
    empty = {**draft()['funding'][0], 'description': stated('A scholarship; the page does not state its value.', 0), 'conditions': silent(),
             'amount': silent(), 'period': silent(), 'status': 'unspecified'}
    assert 'no_benefit' in judge(BODY.replace('$40,000 per year for up to three years', 'See the guidelines'), funding=[empty],
                                 summary=stated('A doctoral award.', 0))[3]


def test_internal_notes_and_unprinted_figures_are_refused():
    record, report, pages, _ = judge()
    shown = record.model_copy(update={'summary': 'An award of $41,500. The quoted lines are short.'})
    assert {'internal_wording', 'figure_not_printed'} <= {f.code for f in findings(shown, report, pages)}


# ------------------------------------------------------------ second reading
def reading(**changes):
    none = {'value': 'not_said', 'lines': []}
    return {**{'levels': {'values': ['doctoral'], 'lines': [4]}, 'degree_award': {'value': 'yes', 'lines': [4]},
               'applications': {'value': 'unclear', 'lines': []}, 'closing_dates': [{'date_text': '5 February 2027', 'lines': [3]}],
               'tuition': none, 'living': none, 'flights': none, 'study_countries': {'values': [], 'lines': []}, 'duties': []}, **changes}


def test_an_agreeing_or_unsure_second_reading_changes_nothing():
    record, report, pages, _ = judge()
    assert second_findings(record, report, pages, reading()) == []
    assert second_findings(record, report, pages, reading(tuition={'value': 'unclear', 'lines': []})) == []
    # A date that its cited line does not print is the reader's mistake, not the record's.
    assert second_findings(record, report, pages, reading(closing_dates=[{'date_text': '9 March 2027', 'lines': [3]}])) == []


def test_a_second_reading_with_a_quoted_line_is_a_finding():
    record, report, pages, _ = judge(BODY + '\nApplications for all applicants must arrive by 1 February 2027')
    found = second_findings(record, report, pages, reading(closing_dates=[{'date_text': '1 February 2027', 'lines': [7]}]))
    assert [f.code for f in found] == ['second_deadline'] and '1 February 2027' in found[0].problem


# ---------------------------------------------------------------- the release
def test_the_release_is_worked_out_from_the_counts(tmp_path):
    path = tmp_path / 'r.json'
    good = {'rules': release.rules(), 'unseen': True, 'sources': 25, 'published': 21, 'accurate': 21, 'critical_errors': 0}
    for change, is_open in (({}, True), ({'critical_errors': 1}, False), ({'accurate': 19}, False), ({'sources': 10, 'accurate': 10}, False),
                            ({'unseen': False}, False), ({'rules': 'older', 'passed': True}, False)):
        path.write_text(json.dumps({**good, **change}))
        assert reliability(path)[0] is is_open, change
    assert not reliability(tmp_path / 'missing.json')[0]


def test_a_verified_candidate_is_published_without_anybody(conn, tmp_path, released):
    register(conn, AWARD)
    assert ingest(conn, tmp_path) == 'published'
    assert row(conn, 'origin', 'revision_provenance', 'opportunity_id') == ('automatic',)
    assert row(conn, 'next_run_at > now()', 'monitor_state', 'opportunity_id') == (True,)
    assert conn.execute('SELECT count(*) FROM operator_actions').fetchone()[0] == 0


def test_verified_records_wait_for_the_evaluation_and_are_then_released(conn, tmp_path, monkeypatch, request):
    register(conn, AWARD)
    assert ingest(conn, tmp_path) == 'ready' and release_ready(conn) == {AWARD.id: 'reliability_evaluation'}
    request.getfixturevalue('released')
    pause(conn, True)
    assert release_ready(conn) == {AWARD.id: 'publication_paused'}
    pause(conn, False)
    assert release_ready(conn) == {AWARD.id: 'published'} and row(conn, 'state') == ('published',) and release_ready(conn) == {}


def test_a_ready_record_that_the_rules_now_refuse_is_read_again_by_itself(conn, tmp_path, released, monkeypatch):
    register(conn, AWARD)
    pause(conn, True)
    assert ingest(conn, tmp_path) == 'ready'
    pause(conn, False)
    conn.execute("UPDATE pending_revisions SET record = jsonb_set(record, '{summary}', '\"See the quoted lines.\"')")
    assert release_ready(conn) == {AWARD.id: 'held'}
    assert row(conn, 'state, failure_category, next_attempt_at <= now()') == ('on_hold', 'gate_rule', True)


def test_a_finding_is_corrected_in_its_field_and_then_published(conn, tmp_path, released):
    body = BODY + '\nScholars are required to return to their home country after the award.'
    fixed = draft(eligibility=[*draft()['eligibility'], {'id': 'return', 'requirement': 'Return to your home country after the award.', 'kind': 'other',
                                                         'blocking': True, 'first_line': 7, 'last_line': 7}])
    extractor = Extractor(draft(), fixed)
    register(conn, AWARD)
    assert ingest(conn, tmp_path, extractor=extractor, fetch=lambda _: page(body)) == 'published'
    assert len(extractor.calls) == 2 and all('return to their home country' in p for p in extractor.calls[1]['problems'])


# ------------------------------------------------------------------ deferral
def test_an_unchanged_page_is_not_sent_to_the_model_again(conn, tmp_path):
    register(conn, AWARD)
    first, second = Extractor(), Extractor()
    now = datetime.now(UTC)
    assert ingest(conn, tmp_path, extractor=first, checker=doubting, now=now) == 'on_hold'
    due = row(conn, 'next_attempt_at')[0]
    assert ingest(conn, tmp_path, extractor=second, now=due) == 'on_hold' and second.calls == []
    assert (row(conn, 'next_attempt_at')[0] - due).days == 30
    changed = BODY.replace('social media', 'our channels')
    assert ingest(conn, tmp_path, extractor=second, now=row(conn, 'next_attempt_at')[0], fetch=lambda _: page(changed)) == 'ready' and second.calls


@pytest.mark.parametrize('words, first_reading', [
    ('See the funding guidelines', False),  # code sees that nothing is said about money: no model call is spent on it
    ('Stipend: see the funding guidelines', True),  # only the reading shows that the benefit is missing
])
def test_a_page_that_says_too_little_is_completed_from_the_pages_it_links_to(conn, tmp_path, words, first_reading):
    thin = BODY.replace('$40,000 per year for up to three years', words)
    nothing = {**draft()['funding'][0], 'description': stated('A scholarship; the page does not state its value.', 0), 'conditions': silent(),
               'amount': silent(), 'period': silent(), 'status': 'unspecified'}
    more = 'Example Doctoral Award – funding guidelines\nThe scholarship pays $40,000 per year for up to three years'
    asked = []
    def fetch(url):
        asked.append(url)
        if url == URL:
            art = page(thin)
            return art.model_copy(update={'provenance': art.provenance.model_copy(update={'links': page_links(
                '<a href="/en/example/funding-guidelines">Funding guidelines</a><a href="/en/news">News</a>', URL)})})
        return page(more, url)
    full = {**draft()['funding'][0], 'description': stated('$40,000 per year.', 8), 'conditions': stated('Paid for up to three years.', 8),
            'amount': stated('$40,000', 8), 'period': stated('per year', 8), 'funding_relationship': stated('grant', 8)}
    register(conn, AWARD)
    outcome = ingest(conn, tmp_path, fetch=fetch, extractor=Extractor(*[draft(funding=[nothing], summary=stated('A doctoral award.', 0))] * first_reading,
                                                                     draft(funding=[full], summary=stated('A doctoral award.', 0))))
    assert outcome == 'ready', row(conn, 'failure_reason')
    assert asked == [URL, 'https://nserc-crsng.canada.ca/en/example/funding-guidelines']
    assert len(row(conn, 'snapshot_ids', 'pending_revisions', 'opportunity_id')[0]) == 2


# ---------------------------------------------------------------- monitoring
@pytest.fixture
def live(conn, tmp_path, released):
    register(conn, AWARD)
    assert ingest(conn, tmp_path) == 'published'
    return conn


def recheck(conn, tmp_path, body, **options):
    return monitor(conn, AWARD.id, fetch=lambda _: page(body, when=datetime.now(UTC)), audit_root=tmp_path / 'm', force=True, **options)


def shown(live):
    from app.api.opportunities import published
    return published(live)


def test_a_verified_change_is_published_with_its_history(live, tmp_path):
    changed = draft(rounds=[{**draft()['rounds'][0], 'deadline': stated('12 March 2027', 3)}])
    assert recheck(live, tmp_path, BODY.replace('5 February 2027', '12 March 2027'), extractor=Extractor(changed), checker=supported_checker) == 'published'
    assert live.execute('SELECT revision, origin FROM revision_provenance ORDER BY 1').fetchall() == [(1, 'automatic'), (2, 'automatic')]
    assert shown(live)[0].deadline.date == '2027-03-12'
    assert 'deadlines' in row(live, 'last_detail', 'monitor_state', 'opportunity_id')[0]


def test_an_unread_date_change_hides_the_old_date_but_not_the_funding(live, tmp_path):
    assert recheck(live, tmp_path, BODY.replace('5 February 2027', '12 March 2027'), extractor=Extractor(), checker=doubting) == 'held'
    record = shown(live)[0]
    assert record.deadline.type == 'unknown' and record.application_status.state == 'unconfirmed' and record.source_check.result == 'changed'
    assert record.components[0].amount == '40,000'


def test_an_unread_change_elsewhere_keeps_the_confirmed_date(live, tmp_path):
    assert recheck(live, tmp_path, BODY.replace('$40,000', '$45,000'), extractor=Extractor(), checker=doubting) == 'held'
    assert shown(live)[0].deadline.date == '2027-02-05'


def test_a_source_that_stays_away_leaves_the_catalogue_and_comes_back(live, tmp_path):
    def gone(_):
        raise FetchFailed('404', kind='not_found')
    monitor(live, AWARD.id, fetch=gone, audit_root=tmp_path / 'm', force=True)
    assert len(shown(live)) == 1
    live.execute("UPDATE monitor_state SET last_success_at = now() - %s", (HIDE_AFTER + timedelta(days=1),))
    live.execute('ALTER TABLE opportunity_revisions DISABLE TRIGGER USER')
    live.execute("UPDATE opportunity_revisions SET checked_at = now() - interval '40 days'")
    assert shown(live) == []
    assert recheck(live, tmp_path, BODY) == 'unchanged' and len(shown(live)) == 1


def test_a_published_mistake_that_a_newer_rule_finds_is_corrected_on_an_unchanged_page(conn, tmp_path, released, monkeypatch):
    """As with the Adelaide record, published without a deadline that its page prints."""

    from app.publication import store
    without = draft(rounds=[{**draft()['rounds'][0], 'label': stated('Applications', 0), 'deadline': silent(), 'stage': silent()}])
    register(conn, AWARD)
    with monkeypatch.context() as before_the_rule:
        before_the_rule.setattr(store, 'findings', lambda *_, **__: ())
        before_the_rule.setattr('app.publication.pipeline.findings', lambda *_, **__: ())
        assert ingest(conn, tmp_path, extractor=Extractor(without)) == 'published'
    assert shown(conn)[0].deadline.type != 'fixed'
    recheck(conn, tmp_path, BODY)  # no model today: the date is at least not shown as settled
    assert row(conn, 'uncertain', 'monitor_state', 'opportunity_id')[0] == ['round:*']
    assert recheck(conn, tmp_path, BODY, extractor=Extractor(), checker=supported_checker) == 'published'
    assert shown(conn)[0].deadline.date == '2027-02-05'
    extractor = Extractor()
    assert recheck(conn, tmp_path, BODY, extractor=extractor, checker=supported_checker) == 'unchanged'
    assert row(conn, 'uncertain', 'monitor_state', 'opportunity_id')[0] == []


# ----------------------------------------------------------- sources, discovery
def test_links_that_may_hold_the_answer_are_found_and_ranked():
    html = '''<a href="/a/benefits">What the award covers</a> <a href="guide.pdf">Call for applications 2027</a> <a href="https://other.example/benefits">Benefits</a>
              <a href="/login">Log in to apply</a> <a href="/a/form.docx">Application form</a> <a href="/a/faq">FAQ</a>'''
    links = page_links(html, 'https://www.example.gov.uk/a/award')
    assert [str(x.url).rsplit('/', 1)[1] for x in rank_links(links, 'Example Award')] == ['benefits', 'guide.pdf']


def test_public_bodies_are_official_and_lookalikes_are_not():
    for host in ('www.new-ministry.gov.uk', 'studies.somewhere.ac.jp', 'www.u-example.edu', 'becas.example.gob.mx'):
        assert is_approved_source(f'https://{host}/x', APPROVED_SOURCE_HOSTS), host
    for host in ('gov.uk.example.com', 'scholarships-gov.uk', 'scholarship.go.co', 'www.scholars4dev.com', 'edu.example.org'):
        assert not is_approved_source(f'https://{host}/x', APPROVED_SOURCE_HOSTS), host


def make_pdf(text):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter()
    sheet = writer.add_blank_page(600, 800)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
    sheet[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(b'BT /F1 11 Tf 40 760 Td 14 TL ' + b' '.join(b'(' + line.encode() + b') Tj T*' for line in text) + b' ET')
    sheet[NameObject('/Contents')] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_an_official_pdf_becomes_evidence_and_a_scan_does_not():
    payload = make_pdf(['Example Doctoral Award guidelines', 'The scholarship pays $40,000 per year for up to three years.'] + ['Applications close 5 February 2027.'] * 5)
    fetched = Fetched(request_url='https://www.example.edu/g.pdf', url='https://www.example.edu/g.pdf', status=200, content_type='application/pdf',
                      charset='utf-8', payload=payload, retrieved_at=datetime.now(UTC))
    snapshot = snapshot_from(fetched)
    assert snapshot.body.startswith('Page 1\n') and '$40,000 per year' in snapshot.body and snapshot.parser_version == 'pdf-text/1'
    with pytest.raises(UnreadablePdf, match='scan'):
        pdf_text(make_pdf([]))


@pytest.mark.parametrize('text, yes', [('Example International Doctoral Scholarship', True), ('How to apply for scholarships', False), ('Scholarships', False),
                                       ('Postdoctoral Research Fellowship Scheme', False), ('Beca de Excelencia Académica', True)])
def test_only_links_that_name_an_award_become_candidates(text, yes):
    assert names_award(text) is yes


def test_a_listing_adds_new_awards_once(conn, tmp_path):
    path = tmp_path / 'd.json'
    url = 'https://www.example.edu/scholarships'
    path.write_text(json.dumps({'listings': [{'url': url, 'provider': 'Example University', 'country': 'CA', 'prefix': 'example'}]}))
    html = '<a href="/s/one">Example Doctoral Excellence Scholarship</a><a href="/s/two">Example Global Master Scholarship</a><a href="/news">News</a>'
    fetch = lambda _: Fetched(request_url=url, url=url, status=200, content_type='text/html', charset='utf-8', payload=html.encode(), retrieved_at=datetime.now(UTC))
    now = datetime.now(UTC)
    assert discover(conn, fetch=fetch, path=path, now=now) == {url: '2 new of 2 named'}
    assert discover(conn, fetch=fetch, path=path, now=now) == {}
    assert discover(conn, fetch=fetch, path=path, now=now + timedelta(days=8)) == {url: '0 new of 2 named'}
    assert conn.execute("SELECT count(*) FROM candidates WHERE cohort = 'discovered' AND state = 'queued'").fetchone()[0] == 2


def test_a_heading_about_awards_in_general_is_not_an_award():
    for name in ('Killam Doctoral Scholarship', 'Felix Scholarships page', 'Image France Excellence Eiffel scholarship program'):
        assert names_award(name), name
    for heading in ('Scholarships and awards', 'Scholarships, loans and funding', "LSE", 'Research grant and project management', 'Grants and financial aid'):
        assert not names_award(heading), heading


def test_an_award_whose_page_failed_is_found_again_without_a_person_or_a_model(conn, tmp_path):
    from app.ingest.recover import recover
    path, now = tmp_path / 'backlog.json', datetime(2027, 1, 4, tzinfo=UTC)
    entry = {'id': 'example-doctoral-award', 'name': 'Example Doctoral Award', 'names': ['Example Doctoral Award'], 'provider': 'Example', 'country': 'CA', 'study_levels': ['doctoral'], 'urls': [URL], 'sites': ['canada.ca']}
    path.write_text(json.dumps({'awards': [entry, {**entry, 'id': 'kept', 'reserved': 'held out'}]}))
    def down(url):
        raise FetchFailed('no answer', kind='unavailable')
    assert recover(conn, fetch=down, path=path, now=now) == {entry['id']: 'unavailable'}
    assert recover(conn, fetch=down, path=path, now=now + timedelta(days=1)) == {}
    assert recover(conn, fetch=lambda _: page('Example Doctoral Award\nNews and events'), path=path, now=now + timedelta(days=8)) == {entry['id']: 'incomplete'}
    # The call on the site of another official body, as when a university reposts a foreign ministry's PDF.
    repost = lambda _: page(url='https://www.university.ac.za/files/example-award.pdf')
    assert recover(conn, fetch=repost, path=path, now=now + timedelta(days=45)) == {entry['id']: 'not_provider'}
    assert recover(conn, fetch=lambda _: page(), path=path, now=now + timedelta(days=140)) == {entry['id']: 'recovered'}
    assert conn.execute('SELECT state FROM candidates WHERE id = %s', (entry['id'],)).fetchone() == ('queued',)


# ----------------------------------------------------------------- autopilot
def test_one_round_takes_a_candidate_to_published_and_monitored(conn, test_dsn, tmp_path, released):
    register(conn, AWARD)
    extractor = Extractor()
    passes = {'EXTRACT': extractor, 'CHECK': supported_checker, 'VERIFY': lambda payload: reading()}.get
    done = run_round(test_dsn, passes=passes, fetch=lambda *_: page(), listing_fetch=lambda url: (_ for _ in ()).throw(FetchFailed('off', kind='unavailable')), audit_root=tmp_path)
    assert done['ingested'] == {AWARD.id: 'published'} and done['release_closed'] is None
    assert conn.execute('SELECT count(*) FROM operator_actions').fetchone()[0] == 0


def test_the_daily_limit_stops_the_model_and_not_the_work(conn, test_dsn, tmp_path, released):
    register(conn, AWARD)
    extractor = Extractor()
    assert ingest_due(conn, extractor, supported_checker, budget=0) == {} and extractor.calls == []
    assert tokens_today(conn) == 0


def test_a_fault_in_one_step_does_not_stop_the_round(conn, test_dsn, tmp_path, released):
    register(conn, AWARD)
    def broken(_):
        raise RuntimeError('unexpected')
    passes = {'EXTRACT': Extractor(), 'CHECK': supported_checker}.get
    done = run_round(test_dsn, passes=passes, fetch=lambda *_: page(), listing_fetch=broken, audit_root=tmp_path)
    assert done['ingested'] == {AWARD.id: 'published'}


def test_the_release_file_is_counted_from_grades_and_opens_only_on_enough_accurate_pages(tmp_path):
    from app.evaluation.release_check import score
    cohort = {'name': 'x', 'cases': [{'id': f'a{i}', 'expected': 'publish'} for i in range(20)] + [{'id': 'prize', 'expected': 'refuse'}]}
    good = {**{f'a{i}': 'accurate' for i in range(16)}, **{f'a{i}': 'held' for i in range(16, 20)}, 'prize': 'held'}
    def opened(grades):
        (tmp_path / 'r.json').write_text(json.dumps(score(cohort, grades)))
        return reliability(tmp_path / 'r.json')[0]
    assert opened(good)
    assert not opened({**good, 'a0': 'minor'})  # 15 of 20
    assert not opened({**good, 'a16': 'critical'})
    assert not opened({**good, 'prize': 'accurate'})  # published although it is no degree award
    with pytest.raises(ValueError):
        score(cohort, {k: g for k, g in good.items() if k != 'a3'})


def test_discovery_does_not_offer_what_is_already_known_or_published(conn, tmp_path, released):
    from dataclasses import replace

    from app.ingest.queue import DuplicateCandidate
    register(conn, AWARD)
    assert ingest(conn, tmp_path) == 'published'
    conn.execute('DELETE FROM candidate_attempts')
    conn.execute('DELETE FROM candidates')  # as after loading the catalogue from files
    with pytest.raises(DuplicateCandidate):
        register(conn, replace(AWARD, id='listed-again', name='The Example Doctoral Award (EDA)', provider='Example Council'))
    assert register(conn, replace(AWARD, id='another-on-the-page', name='Example Travel Prize for Masters'))


def test_no_listed_candidate_of_the_repository_is_taken_for_another(conn):
    from pathlib import Path

    from app.ingest.queue import load_candidates
    for candidate in load_candidates(Path(__file__).resolve().parents[2] / 'content/candidates.json'):
        assert register(conn, candidate), candidate.id
