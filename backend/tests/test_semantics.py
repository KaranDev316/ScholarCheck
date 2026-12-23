"""Claims that quote the right words and still mislead.

Every ``REAL`` case is a wrong record this system produced, with the official
wording it came from. ``mechanical`` assumes the model checker agrees with
everything, as it did when these were approved, so only code can stop them.
Each case is paired with the correct reading of the same words, which must pass.
"""
from datetime import UTC, datetime

import pytest

from app.publication.contracts import SourceSnapshot
from app.publication.draft import Draft, compile_draft
from app.publication.self_check import mechanical
from tests.test_model_pass import draft, silent, stated

URL = 'https://www.kaad.de/en/example/'
IDENTITY = {'id': 'example-award', 'scheme_name': 'Example Award', 'funder': 'Example', 'destinations': ['DE'],
            'links': {'summary_url': URL, 'requirements_url': URL, 'portal_url': URL}}


def funding(line, description, *, relationship='grant', kind='other', conditions=None, amount=None, period=None, status='specified'):
    return {'id': 'award', 'kind': kind, 'status': status, 'description': stated(description, line),
            'conditions': stated(conditions, line) if conditions else silent(), 'amount': stated(amount, line) if amount else silent(),
            'currency': silent(), 'period': stated(period, line) if period else silent(), 'rate_year': silent(),
            'coverage': silent(), 'funding_relationship': stated(relationship, line)}


def round_(line, label, deadline, *, stage='scholarship', intake=None, last=None):
    return {'id': 'round-one', 'label': stated(label, line, last), 'intake': stated(intake, line) if intake else silent(),
            'application_route': silent(), 'deadline': stated(deadline, line) if deadline else silent(), 'stage': stated(stage, line)}


def rule(line, requirement, *, blocking=True, kind='other'):
    return {'id': 'rule-one', 'requirement': requirement, 'kind': kind, 'blocking': blocking, 'first_line': line, 'last_line': line}


@pytest.fixture(autouse=True)
def gate_alone(monkeypatch):
    """Judge the claims as written, without the tidying that would repair some first."""
    monkeypatch.setattr('app.publication.draft.tidy', lambda draft, lines: draft)


def problems(lines, *, retrieved=datetime(2026, 12, 23, tzinfo=UTC), **parts):
    """What the gate says about a proposal over these lines, whatever the checker thinks."""
    page = SourceSnapshot(id='snap-page', url=URL, body='\n'.join(['Example Award for doctoral students', *lines]),
                          retrieved_at=retrieved, parser_version='html-text/3')
    claims = {'summary': stated('An award for doctoral students.', 0), 'rounds': [], 'funding': [funding(0, 'An award.')],
              'eligibility': [rule(0, 'Be a doctoral student.')], **parts}
    proposal = compile_draft(Draft.model_validate(draft(**claims)), [page], IDENTITY)
    result = mechanical(proposal, [page])
    assert result['stage'] == 'decided', result
    return ' / '.join(result['defects'])


# ------------------------------------------------------------------ funding
KAAD_1 = ('orientation of studies or research towards a permanent reintegration into the respective home region '
          '(otherwise the scholarship is considered a loan),')
KAAD_2 = ('a focus of the studies or research on long-term reintegration into the respective home region '
          '(otherwise, the scholarship is considered a loan),')
CONNAUGHT = ('For the 2027-28 and 2028-29 incoming cohorts, as a pilot, the program will include a $10,000 contribution to the graduate '
             'unit, which may allocate the funds as appropriate, to help offset the graduate unit’s funding commitment for the first two '
             'years of the award.')


@pytest.mark.parametrize('line', [KAAD_1, KAAD_2])
def test_real_a_scholarship_that_may_become_a_loan_is_not_a_loan(line):
    condition = 'It is considered a loan if you do not plan to return to your home region.'
    assert 'only in stated circumstances' in problems([line], funding=[funding(1, 'Scholarship support.', relationship='loan', conditions=condition)])
    assert not problems([line], funding=[funding(1, 'Scholarship support.', conditions=condition)])


def test_real_leaving_out_that_a_grant_may_become_a_loan_is_held():
    lines = ['A monthly scholarship is paid.', KAAD_1]
    assert 'leaves out' in problems(lines, funding=[funding(1, 'A monthly scholarship.')])
    assert not problems(lines, funding=[funding(1, 'A monthly scholarship.')],
                        eligibility=[rule(2, 'Plan to return to your home region; otherwise the scholarship is considered a loan.')])


def test_an_ordinary_loan_stays_a_loan():
    assert not problems(['Students receive an interest-free loan.'], funding=[funding(1, 'An interest-free loan.', relationship='loan')])


@pytest.mark.parametrize('line', [
    CONNAUGHT, 'The host department receives $10,000 for each scholar.', 'A $10,000 payment is made to the supervisor.',
    'Supervisors receive a $10,000 research contribution.'])
def test_real_money_for_a_department_or_supervisor_is_not_a_student_benefit(line):
    assert 'not to the student' in problems([line], funding=[funding(1, 'A $10,000 contribution.', amount='$10,000')])


@pytest.mark.parametrize('line', [
    'The scholarship is provided as a $10,000 top-up, in addition to the program’s normal funding package;',
    'A stipend of $10,000 is paid to the student through the graduate unit.',
    'The award, paid by the department to the recipient, is $10,000.'])
def test_money_that_reaches_the_student_is_a_student_benefit(line):
    assert not problems([line], funding=[funding(1, 'A $10,000 award.', amount='$10,000')])


def test_fees_paid_to_the_university_for_the_student_are_a_student_benefit():
    line = 'Tuition fees are paid directly to the university.'
    assert not problems([line], funding=[funding(1, 'Tuition fees are paid.', relationship='tuition_reduction', kind='tuition')])


def test_real_a_cost_the_student_pays_is_not_a_benefit():
    line = ('The cost of UHIP (University Health Insurance Plan) coverage is in addition to the cost of tuition and incidental fees and '
            'should be factored into the program’s funding for international Connaught Doctoral Scholars;')
    benefit = {**funding(1, 'UHIP coverage.', kind='insurance'), 'funding_relationship': silent()}
    assert 'a cost that is extra' in problems([line], funding=[funding(0, 'An award.'), {**benefit, 'id': 'uhip'}])
    covered = 'Your health insurance is covered by the award.'
    assert not problems([covered], funding=[funding(1, 'Health insurance.', kind='insurance')])


def test_a_research_allowance_is_not_living_money():
    line = 'Holders receive a research allowance of $5,000 for project costs.'
    assert 'research' in problems([line], funding=[funding(1, 'An allowance of $5,000.', kind='living_support', amount='$5,000')])
    assert not problems([line], funding=[funding(1, 'A research allowance of $5,000.', amount='$5,000')])


def test_a_one_time_payment_is_not_shown_as_recurring_or_left_unsaid():
    line = 'A one-time award of $5,000 is paid in the first year.'
    assert 'one-time' in problems([line], funding=[funding(1, 'A payment of $5,000.', amount='$5,000')])
    assert not problems([line], funding=[funding(1, 'A one-time payment of $5,000.', amount='$5,000')])


@pytest.mark.parametrize('line,description,refused', [
    ('Awards are highly competitive and are not guaranteed.', 'Guaranteed funding.', True),
    ('A limited number of awards is offered.', 'Every admitted student is guaranteed an award.', True),
    ('All admitted students are guaranteed the award.', 'Guaranteed to all admitted students.', False),
    ('Awards are highly competitive and are not guaranteed.', 'A competitive award; it is not guaranteed.', False)])
def test_guaranteed_is_said_only_when_the_source_guarantees(line, description, refused):
    assert ('guarantee' in problems([line], funding=[funding(1, description)])) == refused


def test_a_maximum_keeps_its_qualifier_wherever_the_source_puts_it():
    line = 'The award is worth $5,000 (maximum).'
    assert 'maximum' in problems([line], funding=[funding(1, 'An award of $5,000.', amount='$5,000')])
    assert not problems([line], funding=[funding(1, 'An award of $5,000 (maximum).', amount='$5,000')])


# ---------------------------------------------------------------- deadlines
KAAD_EAST = ('If you are eligible for the second stage of the application process, the necessary application documents will be sent to you. '
             'The application deadlines for the second stage are 15 January (March scholarship award) and 30 June (September scholarship award) each year.')
SYDNEY = ['Scholarship Commencing research period | Submission deadline | Outcomes Issued from | Outcomes Finalised*',
          'Research Period 1 and 2, 2028 | 10 September 2027 | 16 November 2027 | 20 December 2027',
          'Research Period 3 and 4, 2028* | Mid-December 2027 | Mid-Feb 2028 | Mid-March 2028', '* Estimate']
UBC = ('Graduate programs review and rank the applications they receive, and forward their top applicants to the Faculty of Graduate and '
       'Postdoctoral Studies by 20 January 2027 at 4:00 pm PT.')
UBC_STUDENT = ("The deadline by which applications for Master's-level funding must be submitted to the applicant's UBC graduate program is "
               '1 December 2026 before 5:00 pm PT.')


def test_real_a_second_stage_deadline_says_so():
    assert 'later step' in problems([KAAD_EAST], rounds=[round_(1, 'March scholarship award', '15 January')])
    assert not problems([KAAD_EAST], rounds=[round_(1, 'Second stage, March award', '15 January')])


@pytest.mark.parametrize('label', ['Research Period 3 and 4, 2028', 'Research Period 3 and 4, 2028*', 'Submission deadline'])
def test_real_an_estimated_deadline_says_so(label):
    line = round_(3, label, 'Mid-December 2027', last=4)
    assert 'estimate' in problems(SYDNEY, rounds=[line])


def test_estimated_and_confirmed_rows_of_one_table_are_told_apart():
    assert not problems(SYDNEY, rounds=[round_(3, 'Research Period 3 and 4, 2028 (estimated date)', 'Mid-December 2027', last=4)])
    assert not problems(SYDNEY, rounds=[round_(2, 'Research Period 1 and 2, 2028', '10 September 2027')])


@pytest.mark.parametrize('line,deadline', [('The deadline is expected to be 5 February 2028.', '5 February 2028'),
                                           ('Tentative deadline: 5 February 2028', '5 February 2028')])
def test_a_tentative_date_is_not_a_confirmed_one(line, deadline):
    assert 'estimate' in problems([line], rounds=[round_(1, 'Applications', deadline)])
    assert not problems([line], rounds=[round_(1, 'Applications (expected date)', deadline)])


def test_real_a_nomination_date_is_not_the_students_deadline():
    assert 'nomination' in problems([UBC], rounds=[round_(1, 'Application deadline', '20 January 2027')])
    assert not problems([UBC], rounds=[round_(1, 'Graduate program nomination', '20 January 2027', stage='nomination')])


def test_the_students_own_date_on_the_same_page_still_passes():
    assert not problems([UBC_STUDENT, UBC], rounds=[round_(1, "Applications for Master's funding", '1 December 2026')])


@pytest.mark.parametrize('line', ['Supervisors must nominate candidates by 5 February 2027.',
                                  'Departments must submit their ranked list by 5 February 2027.',
                                  'Nominations close 5 February 2027.'])
def test_supervisor_and_department_dates_are_nominations(line):
    assert 'nomination' in problems([line], rounds=[round_(1, 'Applications', '5 February 2027')])


def test_a_date_for_transcripts_or_references_says_so():
    line = 'Referees must submit their reports by 15 December 2026.'
    assert 'later step' in problems([line], rounds=[round_(1, 'Applications', '15 December 2026')])
    assert not problems([line], rounds=[round_(1, 'Referee reports', '15 December 2026')])


def test_real_a_nomination_round_without_a_date_has_the_nomination_stage():
    line = 'Nominations are made by graduate units in the Winter session based on admission applications.'
    rounds = lambda stage: [round_(1, 'Nominations by graduate units', None, stage=stage)]
    assert 'nomination' in problems([line], rounds=rounds('admission'))
    assert not problems([line], rounds=rounds('nomination'))


def test_an_admission_date_is_not_a_scholarship_date():
    line = 'Apply for admission to the PhD program by 5 February 2027.'
    assert 'admission' in problems([line], rounds=[round_(1, 'Applications', '5 February 2027')])
    assert not problems([line], rounds=[round_(1, 'Applications', '5 February 2027', stage='admission')])


def test_a_date_without_a_year_from_an_earlier_cycle_is_held():
    old = 'Applications for 2024-25 are due 5 February.'
    assert 'earlier cycle' in problems([old], rounds=[round_(1, 'Applications', '5 February')])
    assert not problems(['Applications for 2027-28 are due 5 February.'], rounds=[round_(1, 'Applications', '5 February')])
    assert not problems(['Applications are due 5 February each year.'], rounds=[round_(1, 'Applications', '5 February')])


def test_one_round_with_two_different_dates_is_a_contradiction():
    lines = ['Applications close 5 February 2027.', 'Applications close 12 February 2027.']
    rounds = [round_(1, 'Applications', '5 February 2027'), {**round_(2, 'Applications', '12 February 2027'), 'id': 'round-two'}]
    assert 'two dates' in problems(lines, rounds=rounds)


# -------------------------------------------------------------- eligibility
@pytest.mark.parametrize('line,requirement,blocking,refused', [
    ('Preference may be given to first-year students.', 'Be a first-year student.', True, True),
    ('Preference may be given to first-year students.', 'Preference may be given to first-year students.', False, False),
    ('Applicants should ideally have published.', 'Have a publication.', True, True),
    ('Applicants must hold a degree; preference is given to recent graduates.', 'Hold a degree.', True, False),
    ('Applicants must be citizens of a Commonwealth country.', 'Commonwealth citizenship.', False, True),
    ('Applicants must be citizens of a Commonwealth country.', 'Must be a citizen of a Commonwealth country.', True, False)])
def test_preferred_and_mandatory_are_not_swapped(line, requirement, blocking, refused):
    found = problems([line], eligibility=[rule(1, requirement, blocking=blocking)])
    assert bool(found) == refused, found


def test_an_exception_to_a_requirement_is_kept():
    line = 'All applicants must hold a B2 certificate, except native speakers.'
    assert 'exception' in problems([line], eligibility=[rule(1, 'Hold a B2 certificate.')])
    assert not problems([line], eligibility=[rule(1, 'Hold a B2 certificate, except native speakers.')])


@pytest.mark.parametrize('line,kind,refused', [
    ('Applicants must reside in Ontario.', 'nationality', True), ('Applicants must reside in Ontario.', 'residence', False),
    ('Applicants must be citizens of Taiwan.', 'residence', True), ('Applicants must be citizens of Taiwan.', 'nationality', False),
    ('Applicants must be citizens or permanent residents.', 'nationality', False)])
def test_nationality_and_residence_are_different_requirements(line, kind, refused):
    assert bool(problems([line], eligibility=[rule(1, line, kind=kind)])) == refused


def test_international_eligibility_needs_a_source_that_says_it():
    line = 'Applicants must be enrolled full time.'
    assert 'international' in problems([line], eligibility=[rule(1, 'Open to international students enrolled full time.')])
    assert not problems(['Open to international students.'], eligibility=[rule(1, 'Be an international student.')])


def test_an_overlong_route_is_a_repairable_problem_not_a_crash():
    page = SourceSnapshot(id='snap-page', url=URL, body='Example Award for doctoral students\nApply ' + 'very ' * 60 + 'early', retrieved_at=datetime(2026, 12, 23, tzinfo=UTC), parser_version='html-text/3')
    proposal = compile_draft(Draft.model_validate(draft(summary=stated('An award.', 0), funding=[funding(0, 'An award.')], eligibility=[rule(0, 'Be a doctoral student.')],
                                                        rounds=[round_(0, 'Applications', None)])), [page], IDENTITY)
    long = page.body.split('\n')[1]
    proposal['opportunity']['rounds'][0]['route'] = long
    result = mechanical(proposal, [page])
    assert not result['ok']
