"""The causes of the failed third release evaluation of 24 December 2026, one case each.

Every id is the award that showed the fault. The words are from its official page.
"""
import pytest

from app.models.public import public_record
from app.publication.contracts import OmissionCheck
from app.publication.pipeline import place
from app.publication.second_reading import giver
from app.publication.semantics import BOTH_MASTERS, HELD_BEFORE
from app.publication.settle import _answered
from app.publication.values import value_in_text
from tests.test_autonomy import judge, reading
from tests.test_model_pass import draft, stated
from tests.test_operations import BODY
from tests.test_semantics import funding
from tests.test_tidy import settle as tidied


def named(line, name):
    record, _, pages, _ = judge(BODY + '\n' + line)
    return giver(record, pages, reading(given_by={'name': name, 'lines': [7]}))


@pytest.mark.parametrize('line, name', [
    ('The Award was established in 2014 and is funded by Quentin Maxwell-Jackson in memory of his supervisor.', 'Quentin Maxwell-Jackson'),  # auckland-gwr-ardley
    ('The Scholarship was established in 2023 and is funded by Waste Management NZ Ltd, a recycling provider.', 'Waste Management NZ Ltd'),  # auckland-waste-management
    ('The School offers two scholarships to UK applicants, funded by the UK Froebel Trust.', 'UK Froebel Trust'),  # edinburgh-msc-education-froebel
    ('The University reserves the right to withdraw any of the advertised scholarships it offers.', 'The University')])  # edinburgh-surgery-online
def test_a_donor_or_a_bare_word_is_not_the_provider(line, name):
    assert named(line, name) is None


@pytest.mark.parametrize('line, name', [
    ('The Soroptimist Foundation of Canada annually offers several $8,500 grants.', 'Soroptimist Foundation of Canada'),
    ('Student Deadline: Date set by The Rhodes Trust', 'The Rhodes Trust'),
    ('Students apply to WorkSafeBC directly.', 'WorkSafeBC')])
def test_the_body_that_awards_or_takes_applications_is(line, name):
    assert named(line, name) == name


def test_the_country_of_study_is_the_one_the_programmes_give():  # utoronto-rhodes-scholarship
    record = judge()[0]
    abroad = record.model_copy(update={'programmes': tuple(p.model_copy(update={'country': 'GB'}) for p in record.programmes)})
    assert place(abroad) == {'destinations': ('GB',)} and place(record) == {}
    assert place(record.model_copy(update={'programmes': tuple(p.model_copy(update={'country': None}) for p in record.programmes)})) == {}


def test_a_budget_that_faculties_divide_is_refused():  # ubc-graduate-support-initiative
    line = 'GSI allocations are made to disciplinary Faculties, who in turn allocate those funds amongst their graduate programs.'
    vague = [{**funding(7, 'Tuition awards provided through GSI funding.', status='unspecified', kind='tuition')}]
    assert 'not_one_award' in judge(BODY + '\n' + line, funding=vague)[3]
    assert 'not_one_award' not in judge(BODY + '\n' + line)[3]  # utoronto-connaught-doctoral: a real award with an amount


def test_a_benefit_without_a_figure_is_still_shown():  # auckland-edmund-crampin
    text = 'Compulsory fees are covered; the amount of the fees is not stated.'
    record, report, _, _ = judge(BODY + '\ncompulsory fees', funding=[*draft()['funding'], {**funding(7, text, kind='tuition'), 'id': 'fees'}])
    assert public_record(record, report, report.checked_at).coverage.tuition.state == 'partial'


def test_money_toward_travel_is_not_a_flight():  # utoronto-google-phd-fellowship
    text = 'Contributes toward tuition, living expenses, travel, and personal equipment.'
    record, report, _, _ = judge(BODY + '\ntravel', funding=[*draft()['funding'], {**funding(7, text, kind='travel'), 'id': 'travel'}])
    assert public_record(record, report, report.checked_at).coverage.flights.state == 'unspecified'


def test_all_of_the_uk_fees_is_full_tuition():  # edinburgh-msc-education-froebel
    assert value_in_text('coverage', 'full tuition', 'Each award is worth 100% of the UK tuition fees')
    assert not value_in_text('coverage', 'full tuition', 'Each award is worth 50% of the UK tuition fees')


def test_an_allowance_for_accommodation_is_a_part_of_living_costs():  # utoronto-ghana-scholarship-secretariat
    record = judge(BODY + '\nan allowance for textbooks, accommodations, and airfare', funding=[{**funding(7, 'An allowance for accommodations.', kind='living_support'), 'id': 'living'}])[0]
    assert _answered(OmissionCheck(fact='component:living.coverage', stated=True, detail='Provides an allowance for accommodations.', snapshot_id='snap-page', excerpt='an allowance'), record)


def test_the_academic_year_of_the_award_is_not_a_payment_period():  # edinburgh-llm-european-law
    line = 'One award to cover the full tuition fee rate for the 2026-2027 academic year.'
    item = tidied([line], funding=[funding(1, 'Full tuition.', kind='tuition', period='2026-2027 academic year')])[0].funding[0]
    assert item.period.value is None


def test_a_degree_already_held_opens_no_level():  # edinburgh-carnegie-morgan
    line = "Applicants who already have a master's degree by research or taught are not eligible."
    assert HELD_BEFORE.search(line) and not HELD_BEFORE.search("Open to research or professional master's students.")


def test_a_printed_day_is_shown_when_the_institution_applies():  # edinburgh-leverhulme
    entry = {**draft()['rounds'][0], 'label': stated('Yearly round', 7), 'deadline': stated('15th of October', 7),
             'application_route': stated("submitted by the student's institution", 7)}
    record, report, _, _ = judge(BODY + "\nApplications are submitted by the student's institution and close on the 15th of October", rounds=[entry])
    assert '15th of October' in public_record(record, report, report.checked_at).deadline.note


def test_a_comparison_of_models_can_never_open_the_release():
    from app.evaluation.release_check import compare_set, score
    chosen = compare_set('compare-test', ['release-20261224', 'release-20261225'], seed=1)
    assert len(chosen['cases']) == 24 and sum(c['expected'] == 'refuse' for c in chosen['cases']) == 4
    with pytest.raises(ValueError, match='seen before'):
        score(chosen, {c['id']: 'accurate' for c in chosen['cases']})
