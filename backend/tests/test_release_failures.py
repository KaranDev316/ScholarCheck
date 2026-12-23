"""The causes of the failed release evaluation of 24 December 2026, one case each.

Every id is the award that showed the fault. The words are from its official page.
"""
import json
from datetime import UTC, date, datetime

import pytest

from app.publication import meaning
from app.publication.assurance import LEVEL_NAMES, findings
from app.publication.candidate import ExtractionProposal, extract_candidate
from app.publication.contracts import DecisionType, OmissionCheck
from app.publication.evidence_check import Adjudication
from app.publication.pipeline import validate
from app.publication.second_reading import second_findings
from app.models.public import public_record
from tests.test_autonomy import judge, reading
from tests.test_evaluation import supported_checker
from tests.test_model_pass import draft, silent, stated
from tests.test_operations import AWARD, BODY, Extractor, page
from tests.test_tidy import settle as tidied
from tests.test_semantics import funding


def run(tmp_path, checker, *drafts, body=BODY, reader=None, repairs=1):
    extractor = Extractor(*(drafts or (draft(),)))
    result = validate([page(body).snapshot], extractor, checker, tmp_path / 'audit', identity=AWARD.identity, repairs=repairs, reader=reader)
    return result, extractor


def disputing(kind, reason='The source does not say how much is covered.'):
    def check(payload):
        answers = supported_checker(payload)
        for a in answers['adjudications']:
            if a['fact'].endswith('.' + kind):
                a.update(result='unsupported', reason=reason, applies_to=None)
        return answers
    return check


# ------------------------------------------------------- claim less, do not hold
def test_a_disputed_kind_of_money_is_left_open_and_the_rest_is_published(tmp_path):  # campusfrance-europa
    (candidate, report, decision), extractor = run(tmp_path, disputing('funding_relationship', 'Priority housing is not money.'))
    assert decision.decision is DecisionType.PUBLISH and len(extractor.calls) == 1
    assert {c.relationship.value for c in candidate.opportunity.funding_components} == {'not_stated'}
    assert json.loads((tmp_path / 'audit/settled.json').read_text())['before']


def test_a_dispute_about_cover_weakens_the_claim(tmp_path):  # manchester-women-in-stem, uq-aboriginal-research, anu-a-l-hales
    body = BODY + '\nThe award covers tuition fees.'
    fees = {**draft()['funding'][0], 'id': 'fees', 'kind': 'tuition', 'description': stated('The award covers tuition fees.', 7), 'conditions': silent(),
            'amount': silent(), 'period': silent(), 'coverage': stated('full tuition', 7), 'funding_relationship': stated('tuition_reduction', 7)}
    (candidate, report, decision), _ = run(tmp_path, disputing('coverage'), draft(funding=[*draft()['funding'], fees]), body=body)
    assert decision.decision is DecisionType.PUBLISH
    assert public_record(candidate.opportunity, report, report.checked_at).coverage.tuition.state == 'partial'


def test_a_loan_is_never_left_open_quietly(tmp_path):
    loan = {**draft()['funding'][0], 'description': stated('A loan of $40,000 per year that must be repaid.', 2)}
    (_, _, decision), _ = run(tmp_path, disputing('funding_relationship', 'It must be repaid.'), draft(funding=[loan]),
                              body=BODY.replace('$40,000 per year', 'A loan of $40,000 per year, to be repaid,'), repairs=0)
    assert decision.decision is not DecisionType.PUBLISH


@pytest.mark.parametrize('kind', ['amount', 'eligibility_restriction', 'deadline', 'programme'])
def test_a_dispute_about_a_figure_date_level_or_rule_still_holds(tmp_path, kind):
    (_, _, decision), _ = run(tmp_path, disputing(kind), repairs=0)
    assert decision.decision is DecisionType.HOLD


def test_what_another_field_prints_is_not_left_out(tmp_path):  # auckland-gavin-walker, utoronto-presidents-impact
    from app.publication.settle import _answered
    record = judge()[0]
    part = record.funding_components[0]
    record = record.model_copy(update={'funding_components': (part.model_copy(update={'conditions': ('Tenure: One year.',)}),),
                                       'summary': 'For the 2027–28 cohort.'})
    said = lambda fact, detail: OmissionCheck(fact=fact, stated=True, detail=detail)
    assert _answered(said(f'component:{part.id}.period', 'Tenure: 1 year'), record)
    assert not _answered(said(f'component:{part.id}.period', 'Tenure: three years'), record)
    assert not _answered(said(f'component:{part.id}.period', 'paid monthly'), record)
    intake = f'round:{record.rounds[0].id}.intake'
    assert _answered(said(intake, 'The 2027-28 cohort'), record)
    assert not _answered(said(intake, 'The programme commences in September 2028'), record)
    assert not _answered(said(f'component:{part.id}.amount', 'One year'), record)


def test_a_problem_that_a_repair_uncovers_gets_one_repair_of_its_own(tmp_path):
    asked = []
    def check(payload):
        answers = supported_checker(payload)
        asked.append(1)
        kind = {1: 'summary', 2: 'eligibility_restriction'}.get(len(asked))
        for a in answers['adjudications']:
            if a['fact'].endswith(f'.{kind}'):
                a.update(result='unsupported', reason='Not what the lines say.', applies_to=None)
        return answers
    drafts = [draft(summary=stated(f'A doctoral award, version {n}.', 0)) for n in 'abc']
    (_, _, decision), extractor = run(tmp_path, check, *drafts)
    assert decision.decision is DecisionType.PUBLISH and len(extractor.calls) == 3


def test_the_same_dispute_does_not_buy_another_repair(tmp_path):
    drafts = [draft(summary=stated(f'A doctoral award, version {n}.', 0)) for n in 'abcd']
    (_, _, decision), extractor = run(tmp_path, disputing('summary'), *drafts)
    assert decision.decision is DecisionType.HOLD and len(extractor.calls) == 2


# ------------------------------------------------------------- the blind reader
def test_a_part_of_a_degree_is_degree_study():  # auckland-murray
    record, report, pages, _ = judge(BODY + '\nApplicable study: Part IV of a BE(Hons) in Mechanical Engineering\nFor an exchange semester abroad')
    no = lambda line: reading(degree_award={'value': 'no', 'lines': [line]})
    assert second_findings(record, report, pages, no(7)) == []
    assert [f.code for f in second_findings(record, report, pages, no(8))] == ['not_a_degree']
    # The two out-of-scope pages that a looser rule would have let through.
    for words in ('Fellowships to undertake a programme of professional development at a UK host organisation',
                  'The annual awards promote the important research undertaken by doctoral Commonwealth Scholars'):  # cscuk
        record, report, pages, _ = judge(BODY + '\n' + words)
        assert [f.code for f in second_findings(record, report, pages, no(7))] == ['not_a_degree']
    assert LEVEL_NAMES['bachelor'].search('Part IV of a BE(Hons)')


def test_a_moving_allowance_is_not_airfare():  # anu-a-l-hales
    record, report, pages, _ = judge(BODY + '\nThis allowance is to help cover costs for travel and relocation expenses.\nA return flight is paid.')
    pays = lambda line: reading(flights={'value': 'part', 'lines': [line]})
    assert second_findings(record, report, pages, pays(7)) == []
    assert [f.code for f in second_findings(record, report, pages, pays(8))] == ['second_cover']


# ---------------------------------------------------------- dates and the status
def test_an_award_that_is_discontinued_does_not_promise_a_next_round():  # ubc-canada-impact (the critical error)
    body = BODY + '\nDeadline\nDiscontinued'
    assert 'discontinued_not_shown' in judge(body)[3]
    record, report, _, codes = judge(body, summary=stated('This award is discontinued. It paid $40,000 per year.', 0))
    shown = public_record(record, report, report.checked_at)
    assert codes == [] and shown.application_status.state == 'discontinued' and 'next round' not in shown.deadline.note
    assert 'discontinued_not_shown' not in judge(BODY + '\nThe separate travel fund was discontinued in 2019.')[3]


def test_a_day_written_with_of_is_a_date():  # edinburgh-boloz-kulesza
    from app.models.public import _parse_iso_deadline
    assert _parse_iso_deadline('23:59 (UK Time) Wednesday 23rd of June 2027') == '2027-06-23'
    assert meaning.dates_in('Wednesday 23rd of June 2027') == [date(2027, 6, 23)]


def test_a_round_that_is_over_on_a_page_not_open_is_marked_closed():  # auckland-gavin-walker
    entry = {**draft()['rounds'][0], 'label': stated('2026 applications', 2), 'deadline': stated('15 April 2026', 2), 'stage': stated('scholarship', 2)}
    label = lambda *lines: tidied(list(lines), rounds=[entry])[0].rounds[0].label.value
    assert label('Application status: Not currently open for applications', 'Closing date: 15 April 2026') == '2026 applications (closed)'
    assert label('How to apply', 'Closing date: 15 April 2026') == '2026 applications'


def test_the_day_for_results_is_not_a_missed_deadline():  # manchester-humanitarian
    assert judge(BODY + '\nWe will email all applicants with the outcome of their application by Monday, 19 July 2027.')[3] == []


def test_the_award_has_its_own_day_and_the_course_day_is_said_beside_it():  # manchester-humanitarian
    award = {**draft()['rounds'][0], 'deadline': stated('5 February 2097', 3)}
    course = {**award, 'id': 'course', 'label': stated('Course application', 7), 'deadline': stated('13 January 2097', 7), 'stage': stated('admission', 7)}
    record, report, _, _ = judge(BODY.replace('2027', '2097') + '\nApply for admission to the course by 13 January 2097', rounds=[award, course])
    shown = public_record(record, report, report.checked_at)
    assert shown.deadline.date == '2097-02-05' and '13 January 2097' in shown.deadline.note
    assert '5 February 2097' in shown.application_status.note
    record, report, _, _ = judge(BODY + '\nApply for admission to the course by 13 January 2097', rounds=[course])
    assert public_record(record, report, report.checked_at).deadline.date == '2097-01-13'


def test_a_figure_of_the_stipend_is_not_asked_of_the_tuition(tmp_path):  # edinburgh-kathleen-meek
    line = 'The award provides full tuition fees with an annual stipend. The current level is £21,805.'
    parts = [{**funding(3, 'Full tuition fees.'), 'id': 'fees'}, {**funding(3, 'A stipend. The current level is £21,805.'), 'id': 'stipend'}]
    from app.publication.gates import _quoted_but_unstated
    record, report, _, _ = judge(BODY.replace(BODY.splitlines()[2], line), funding=[
        {**p, 'description': stated(p['description']['value'], 2), 'funding_relationship': stated('grant', 2)} for p in parts])
    assert _quoted_but_unstated(record, report.facts) == []


@pytest.mark.parametrize('text', ['Award Guidelines', 'Award Name', 'How to Apply for UBC Scholarships', 'UBC Scholarship FAQs'])
def test_a_heading_or_help_page_is_not_offered_as_an_award(text):  # two of the 33 pages
    from app.ingest.discover import names_award
    assert not names_award(text)
