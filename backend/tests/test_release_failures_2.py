"""The causes of the failed second release evaluation of 24 December 2026, one case each.

Every id is the award that showed the fault. The words are from its official page.
"""
import pytest

from app.publication import meaning
from app.publication.assurance import _digits, findings
from app.publication.contracts import DecisionType, OmissionCheck
from app.publication.second_reading import giver, second_findings
from app.publication.settle import _answered
from app.models.public import public_record
from tests.test_autonomy import judge, reading
from tests.test_evaluation import supported_checker
from tests.test_model_pass import draft, silent, stated
from tests.test_operations import AWARD, BODY, Extractor, page
from tests.test_semantics import funding
from tests.test_tidy import rule, settle as tidied


def codes(body, listed=False, **changes):
    record, report, pages, _ = judge(body, **changes)
    return [f.code for f in findings(record, report, pages, listed=listed)]


def test_two_rounds_on_one_day_do_not_crash():  # ubc-igf-5th-year-award
    first = {**draft()['rounds'][0], 'deadline': stated('5 February 2097', 3)}
    record, report, _, _ = judge(BODY.replace('2027', '2097'), rounds=[first, {**first, 'id': 'second'}])
    assert public_record(record, report, report.checked_at).deadline.date == '2097-02-05'


# --------------------------------------------------------------- out of scope
def test_a_page_about_a_group_of_awards_is_refused():  # utoronto-need-based-awards-osotf
    assert 'not_one_award' in codes(BODY + '\nNeed-based awards require financial need, in addition to any other eligibility requirements stated for the specific award.')
    assert 'not_one_award' in codes(BODY + '\nOSOTF awards refer to a category of need-based awards for Ontario residents.')
    assert codes(BODY + '\nThe award is one of the awards of the council.') == []


def test_a_prize_for_people_who_have_finished_the_degree_is_refused():  # auckland-judge-karina-williams
    line = 'An Award to recognise undergraduate Law students of Maori descent who have met the requirements to graduate.'
    assert 'not_a_degree' in codes(BODY + '\n' + line, eligibility=[rule(7, 'Applicants must have met the requirements to graduate.')])


def test_finishing_an_earlier_degree_is_not_a_reason_to_refuse():  # uq-a-g-mccready
    assert codes(BODY + '\nhave completed the requirements for the Bachelor of Arts program at UQ',
                 eligibility=[rule(7, 'Have completed the requirements for the Bachelor of Arts program at UQ.')]) == []


def test_the_blind_reader_can_say_that_the_page_is_no_single_award():
    record, report, pages, _ = judge()
    said = lambda value: [f.code for f in second_findings(record, report, pages, reading(one_award={'value': value, 'lines': [0]}))]
    assert said('no') == ['not_one_award'] and said('yes') == [] and said('unclear') == []


# --------------------------------------------------------------- who gives it
OTHER = BODY + '\nThe Soroptimist Foundation of Canada annually offers several $8,500 grants.\nApply through the Faculty of Graduate Studies.'


def run(tmp_path, body, listed, **answers):
    extractor = Extractor(draft())
    return validate_with(tmp_path, body, extractor, listed, lambda _: reading(**answers))


def validate_with(tmp_path, body, extractor, listed, reader, checker=supported_checker):
    from app.publication.pipeline import validate
    return validate([page(body).snapshot], extractor, checker, tmp_path / 'audit', identity=AWARD.identity, repairs=1, reader=reader, listed=listed)


def test_the_body_that_gives_a_listed_award_is_shown_as_its_provider(tmp_path):  # ubc-soroptimist, ubc-worksafebc, ubc-john-peters-humphrey
    given = {'name': 'Soroptimist Foundation of Canada', 'lines': [7]}
    candidate, report, decision = run(tmp_path, OTHER, True, given_by=given)
    assert decision.decision is DecisionType.PUBLISH and candidate.opportunity.funder == 'Soroptimist Foundation of Canada'
    assert public_record(candidate.opportunity, report, report.checked_at).provider == 'Soroptimist Foundation of Canada'


def test_a_known_provider_is_never_replaced(tmp_path):
    candidate, _, decision = run(tmp_path, OTHER, False, given_by={'name': 'Soroptimist Foundation of Canada', 'lines': [7]})
    assert decision.decision is DecisionType.PUBLISH and candidate.opportunity.funder == AWARD.provider


@pytest.mark.parametrize('name, lines', [('Rhodes Trust Oxford', [7]), ('Soroptimist Foundation of Canada', [2]), ('Faculty of Graduate Studies', [8]), (None, [])])
def test_a_name_that_the_cited_line_does_not_print_changes_nothing(name, lines):
    record, _, pages, _ = judge(OTHER)
    assert giver(record, pages, reading(given_by={'name': name, 'lines': lines})) is None


def test_an_award_on_the_providers_own_list_need_not_name_the_provider():  # edinburgh-william-hunter-sharpe, edinburgh-colt-foundation
    record, report, pages, _ = judge()
    links = record.links.model_copy(update={'requirements_url': type(record.links.requirements_url)('https://registryservices.ed.ac.uk/award')})
    record = record.model_copy(update={'funder': 'University of Edinburgh', 'links': links})
    assert 'provider_not_named' in [f.code for f in findings(record, report, pages)]
    assert 'provider_not_named' not in [f.code for f in findings(record, report, pages, listed=True)]


# ------------------------------------------------------------------ the money
def test_money_without_a_purpose_is_not_living_support():  # auckland-te-herenga, edinburgh-informatics
    part = lambda line, **more: tidied([line], funding=[{**funding(1, line, kind='living_support'), 'coverage': stated('living costs', 1), **more}])[0].funding[0]
    item = part('A scholar will receive around £1,000 per annum and the scholar may be offered a placement.')
    assert item.kind.value == 'other' and item.coverage.value is None
    assert part('A $20,000 stipend for the holder of the award.').kind.value == 'living_support'
    assert part('The award provides $7,000 to help with living costs.').kind.value == 'living_support'


def test_tuition_free_study_at_public_universities_is_not_partial():  # nawa-the-lukasiewicz
    record, report, _, _ = judge(BODY + '\nThe Programme enables tuition-free studies at public universities in Poland', funding=[
        *draft()['funding'], {**funding(7, 'Tuition-free studies at public universities in Poland.', kind='tuition'), 'id': 'fees', 'coverage': stated('full tuition', 7)}])
    assert public_record(record, report, report.checked_at).coverage.tuition.state == 'stated'


def test_a_contribution_to_living_costs_needs_no_cover_claim():  # uq-the-queensland-commitment
    record, _, _, _ = judge(BODY + '\n$7,000 per year to help with living costs', funding=[{**funding(7, '$7,000 per year to help with living costs', kind='living_support'), 'id': 'living'}])
    entry = lambda detail: OmissionCheck(fact='component:living.coverage', stated=True, detail=detail, snapshot_id='snap-page', excerpt='$7,000 per year')
    assert _answered(entry('The scholarship provides $7,000 per year to help with living costs.'), record)
    assert not _answered(entry('The scholarship value includes a living stipend; this is a stipend in its own right.'), record)


def test_cover_that_only_some_holders_get_is_shown_as_partial(tmp_path):  # manchester-equity-and-merit
    body = BODY + '\nFor students who will be studying in Manchester, the award includes return international airfares.'
    flights = {**funding(7, 'Return international airfares for students who will be studying in Manchester.', kind='travel'), 'id': 'flights', 'coverage': stated('flights', 7)}
    answer = lambda _: reading(flights={'value': 'part', 'lines': [7]})
    candidate, report, decision = validate_with(tmp_path, body, Extractor(draft(funding=[*draft()['funding'], flights])), False, answer)
    assert decision.decision is DecisionType.PUBLISH
    shown = public_record(candidate.opportunity, report, report.checked_at).coverage.flights
    assert shown.state == 'partial' and 'studying in Manchester' in shown.detail
    assert (tmp_path / 'audit/settled.json').exists()


def test_the_income_of_a_fund_is_a_benefit():  # uq-a-g-mccready
    record, _, _, _ = judge(BODY + '\nEqual to the annual income from the fund', funding=[funding(7, 'Equal to the annual income from the fund')])
    assert meaning.is_concrete(record.funding_components[0])


def test_a_day_and_a_year_are_two_figures():  # ubc-strengthening-mothers
    assert _digits('opening September 1, 2026') == {'1', '2026'}
    assert _digits('$12,026 and 15 916,05') == {'12026', '1591605'}


# --------------------------------------------------------------- level, place
def test_postgraduate_without_a_degree_needs_the_rules_of_the_award():  # auckland-james-fawcett
    from tests.test_autonomy import judge as j
    body = BODY.replace('doctoral program', 'postgraduate research programme') + '\nresearch-based study'
    programme = {**draft()['programmes'][0], 'degree_level': 'research_master'}
    assert 'level_open' in j(body, programmes=[programme])[3]
    assert 'level_open' not in j(body + '\na postgraduate honours, masters or PhD programme', programmes=[programme])[3]


def test_an_award_for_study_anywhere_is_not_shown_for_one_country():  # ubc-john-peters-humphrey
    assert 'studied_elsewhere' in codes(BODY + '\nGraduate studies at leading graduate institutions in Canada or world-wide.')
    assert codes(BODY + '\nThe university welcomes study by UK and overseas applicants.') == []
    assert codes(BODY + '\nStudy travel grant towards the cost of study-related travel within the UK or overseas.') == []  # commonwealth-shared
