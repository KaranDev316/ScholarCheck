"""What code settles from the page before a draft is judged, and what it must leave alone."""
from datetime import UTC, datetime

import pytest

from app.publication.checklist import build_checklist, settled_claims
from app.publication.contracts import SourceSnapshot
from app.publication.draft import Draft, DraftPatch, DraftRefused, apply_patch, compile_draft, numbered_lines
from app.publication.self_check import mechanical
from app.publication.tidy import tidy
from tests.test_model_pass import draft, silent, stated
from tests.test_semantics import CONNAUGHT, IDENTITY, SYDNEY, URL, funding, round_, rule

TABLE = ['Tarification', 'Par crédit | Par trimestre | Par année (3 trimestres)', '353,69 $ | 5 305,35 $ | 15 916,05 $',
         'Tarification 2026-2027. Tous les montants indiqués sont en dollars canadiens.']


def settle(lines, **parts):
    page = SourceSnapshot(id='snap-page', url=URL, body='\n'.join(['Example Award for doctoral students', *lines]),
                          retrieved_at=datetime(2026, 12, 23, tzinfo=UTC), parser_version='html-text/3')
    body = Draft.model_validate(draft(**{'summary': stated('An award for doctoral students.', 0), 'rounds': [], 'funding': [funding(0, 'An award.')],
                                         'eligibility': [rule(0, 'Be a doctoral student.')], **parts}))
    result = mechanical(compile_draft(body, [page], IDENTITY), [page])
    return tidy(body, numbered_lines([page])), result.get('defects', result['reasons'])


def test_a_table_figure_gets_its_own_heading_currency_and_year():
    part = {**funding(0, 'A fee exemption award.', amount='15 916,05'), 'amount': stated('15 916,05', 3)}
    done, defects = settle(TABLE, funding=[part])
    item = done.funding[0]
    assert (item.period.value, item.period.first_line) == ('Par année (3 trimestres)', 2)
    assert (item.currency.value, item.rate_year.value) == ('CAD', '2026-2027') and defects == []


def test_a_bare_dollar_sign_is_never_given_a_currency():
    item = settle(['The award pays $10,000 per year.'], funding=[{**funding(1, 'An award of $10,000.', amount='$10,000'), 'currency': stated('CAD', 1)}])[0].funding[0]
    assert item.currency.value is None


def test_a_note_under_another_table_is_not_used():
    lines = [*TABLE[:3], 'Autre bourse', 'Par année', '9 000,00 $', 'Les prix ci-dessus : 2026-2027, dollars canadiens.']
    item = settle(lines, funding=[{**funding(0, 'A fee award.'), 'amount': stated('15 916,05', 3)}])[0].funding[0]
    assert item.currency.value is None and item.rate_year.value is None


def test_a_quote_off_by_a_line_is_pointed_at_the_only_line_that_fits():
    lines = ['Dates', 'Applications close 5 February 2027.', 'Contact us']
    assert settle(lines, rounds=[round_(1, 'Applications', '5 February 2027')])[0].rounds[0].deadline.first_line == 2
    twice = ['Dates', 'Round A closes 5 February 2027.', 'Round B closes 5 February 2027.']
    assert settle(twice, rounds=[round_(1, 'Applications', '5 February 2027')])[0].rounds[0].deadline.first_line == 1


def test_an_estimate_in_the_footnote_is_added_to_the_label():
    done, defects = settle(SYDNEY, rounds=[round_(3, 'Research Period 3 and 4, 2028*', 'Mid-December 2027')])
    assert done.rounds[0].label.value == 'Research Period 3 and 4, 2028 (estimated date)' and defects == []
    assert settle(SYDNEY, rounds=[round_(2, 'Period 1', '10 September 2027')])[0].rounds[0].label.value == 'Period 1'


def test_money_for_the_department_is_left_out_but_never_the_whole_award():
    other = {**funding(1, 'A contribution.', amount='$10,000'), 'id': 'unit'}
    assert [f.id for f in settle([CONNAUGHT], funding=[funding(0, 'An award.'), other])[0].funding] == ['award']
    alone, defects = settle([CONNAUGHT], funding=[other])
    assert [f.id for f in alone.funding] == ['unit'] and any('not to the student' in d for d in defects)


def test_full_coverage_is_withdrawn_when_the_source_does_not_say_full():
    part = {**funding(1, 'Tuition support.', kind='tuition', relationship='tuition_reduction'), 'coverage': stated('full tuition', 1)}
    done, defects = settle(['The award helps with tuition fees.'], funding=[part])
    assert done.funding[0].coverage.value is None and defects == []


def test_words_given_without_lines_are_found_on_the_page_or_refused():
    lines = ['Student Deadline', 'Applications close 5 February 2027.']
    entry = {**round_(2, 'x', '5 February 2027'), 'label': 'Student Deadline'}
    done, defects = settle(lines, rounds=[entry])
    assert done.rounds[0].label.first_line == 1 and defects == []
    with pytest.raises(DraftRefused, match='without the source lines'):
        settle(lines, summary='A generous award.')


def test_only_fields_that_mean_something_alone_are_asked_about():
    from app.publication.facts import not_applicable
    assert not_applicable('component:a', 'currency', set()) and not not_applicable('component:a', 'currency', {'component:a.amount'})
    assert not_applicable('round:r', 'stage', set()) and not not_applicable('round:r', 'stage', {'round:r.deadline'})
    assert not any(not_applicable(s, k, set()) for s, k in (('component:a', 'amount'), ('round:r', 'deadline'), ('component:a', 'conditions')))


def test_the_kind_of_money_is_cited_where_it_is_said_or_not_claimed():
    lines = ['The scholarship pays students.', 'Contact us']
    part = {**funding(1, 'A scholarship.'), 'funding_relationship': stated('grant', 2)}
    assert settle(lines, funding=[part])[0].funding[0].funding_relationship.first_line == 1
    # Words the code does not know are kept with their line, and the evidence checker judges them.
    part = {**funding(1, 'Support.'), 'funding_relationship': stated('grant', 2)}
    kept = settle(['CIHR has a mechanism.', 'Contact us'], funding=[part])[0].funding[0].funding_relationship
    assert (kept.value, kept.first_line) == ('grant', 2)
    part = {**funding(1, 'Support.'), 'funding_relationship': stated('grant', 1)}
    assert settle(['This sum must be repaid.'], funding=[part])[0].funding[0].funding_relationship.value is None


@pytest.mark.parametrize('line,requirement,blocking', [
    ('Preference may be given to first-year students.', 'Preference for first-year students.', False),
    ('Preference may be given to first-year students.', 'Be a first-year student.', True)])  # a changed meaning is not tidied away
def test_only_a_correctly_worded_preference_is_marked_optional(line, requirement, blocking):
    assert settle([line], eligibility=[rule(1, requirement)])[0].eligibility[0].blocking is blocking


def test_a_repair_replaces_only_what_it_names():
    before = draft(funding=[funding(0, 'One.'), {**funding(0, 'Two.'), 'id': 'second'}])
    patch = DraftPatch.model_validate({'funding': [funding(0, 'Corrected.')], 'remove': ['funding:second']})
    after = apply_patch(before, patch)
    assert [f['description']['value'] for f in after['funding']] == ['Corrected.']
    assert after['rounds'] == before['rounds'] and after['summary'] == before['summary']


def test_only_an_identical_supported_claim_is_not_asked_again():
    from tests.test_evaluation import supported_checker
    page = SourceSnapshot(id='snap-page', url=URL, body='Example Award for doctoral students\nPreference is given to women.',
                          retrieved_at=datetime(2026, 12, 23, tzinfo=UTC), parser_version='html-text/3')
    from app.publication.candidate import ExtractionProposal, extract_candidate
    def candidate(requirement):
        body = draft(summary=stated('An award.', 0), rounds=[], funding=[funding(0, 'An award.')], eligibility=[rule(1, requirement, blocking=False)])
        return extract_candidate(ExtractionProposal.model_validate(compile_draft(Draft.model_validate(body), [page], IDENTITY)), {page.id: page}).model_dump(mode='json')
    first, second = candidate('Preference for women.'), candidate('Women are preferred.')
    verdicts = supported_checker({'candidate': first})['adjudications']
    settled = settled_claims(first, verdicts)
    assert build_checklist(first, [page], settled)[0]['claims'] == []
    asked = build_checklist(second, [page], settled)[0]['claims']
    assert len(asked) == 1 and 'Women are preferred' in asked[0]['claim']
    verdicts[0]['result'] = 'unclear'
    assert len(build_checklist(first, [page], settled_claims(first, verdicts))[0]['claims']) == 1


def test_a_named_cost_is_recorded_as_covered_but_a_top_up_is_not():
    line = 'CSC will provide each student with a living allowance for the term of the scholarship, a return airfare to Australia and health cover.'
    cover = lambda text, kind, at=line: settle([at], funding=[funding(1, text, kind=kind)])[0].funding[0].coverage.value
    assert cover('A living allowance for the term of the scholarship.', 'living_support') == 'living costs'
    assert cover('A return airfare to Australia.', 'travel') == 'flights'
    assert cover('The cost of health cover.', 'insurance') is None
    top_up = 'UOW will also provide a top-up living allowance stipend.'
    assert cover('A top-up living allowance stipend.', 'living_support', top_up) is None
    assert cover('A travel grant for conferences.', 'travel', 'A travel grant for conferences; airfare is not included.') is None


def test_real_a_benefit_that_says_nothing_is_left_out_or_refused(monkeypatch):
    blank = {**funding(1, 'x', relationship='grant'), 'id': 'blank', 'description': silent(), 'funding_relationship': silent()}
    lines = ['Two awards of up to $10,000 are available.']
    award = funding(1, 'An award of up to $10,000.')
    assert [i.id for i in settle(lines, funding=[award, blank])[0].funding] == ['award']
    monkeypatch.setattr('app.publication.draft.tidy', lambda draft, lines: draft)
    assert any('says nothing' in d for d in settle(lines, funding=[award, blank])[1])


def test_real_an_allowance_without_a_figure_is_partial_and_has_an_answer_that_passes():
    """China Scholarship Council pages: "covered" was refused by the gate, "not stated" by the checker."""
    from app.publication.facts import not_applicable
    line = 'CSC will provide each student with a living allowance for the term of the scholarship, a return airfare to Australia and health cover.'
    done = settle([line], funding=[funding(1, 'A living allowance for the term of the scholarship.', kind='living_support', status='unspecified'),
                                   {**funding(1, 'A return airfare to Australia.', kind='travel', status='unspecified'), 'id': 'fare'}])[0].funding
    assert [(i.status.value, i.coverage.value) for i in done] == [('partial', None), ('specified', 'flights')]
    assert not_applicable('component:a', 'coverage', set(), {'component:a'})
    assert not not_applicable('component:a', 'coverage', {'component:a.amount'}, {'component:a'})
    assert not not_applicable('component:a', 'coverage', set())


@pytest.mark.parametrize('line', ['A contribution towards airfare.', 'Airfare up to $2,000.', 'A one-way airfare.', 'Airfare may be paid.'])
def test_a_limited_airfare_is_never_called_covered(line):
    item = settle([line], funding=[funding(1, line, kind='travel', status='partial')])[0].funding[0]
    assert (item.status.value, item.coverage.value) == ('partial', None)


def test_only_partial_living_support_is_spared_the_coverage_question():
    page = SourceSnapshot(id='snap-page', url=URL, body='Example Award for doctoral students\nPays a living allowance, some tuition and a services fee.',
                          retrieved_at=datetime(2026, 12, 23, tzinfo=UTC), parser_version='html-text/3')
    parts = [{**funding(1, text, kind=kind, relationship=relation, status='partial'), 'id': name} for name, text, kind, relation in (
        ('living', 'A living allowance.', 'living_support', 'grant'), ('fees', 'Some tuition.', 'tuition', 'tuition_reduction'), ('other', 'A services fee.', 'other', 'grant'))]
    body = Draft.model_validate(draft(summary=stated('An award for doctoral students.', 0), rounds=[], funding=parts, eligibility=[rule(0, 'Be a doctoral student.')]))
    from app.publication.candidate import ExtractionProposal, extract_candidate
    made = extract_candidate(ExtractionProposal.model_validate(compile_draft(body, [page], IDENTITY)), {page.id: page}).model_dump(mode='json')
    asked = {s['field']: s['question'] for s in build_checklist(made, [page])[0]['silences'] if s['field'].endswith('.coverage')}
    assert sorted(asked) == ['component:fees.coverage', 'component:other.coverage'] and 'WHOLE tuition' in asked['component:fees.coverage']
