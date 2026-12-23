"""The clean-up keeps what it cannot judge, and removes only what the quote contradicts."""
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.domain.models import Round
from app.models.public import public_record
from app.publication.checklist import CHECK_INSTRUCTIONS, build_checklist
from app.publication.facts import MaterialFacts
from app.publication.values import contradiction
from tests.publication_helpers import sample_record
from tests.test_model_pass import draft, silent
from tests.test_semantics import funding
from tests.test_tidy import settle, stated

REMOVED = json.loads((Path(__file__).parent / 'data/removed_answers.json').read_text())['blanks']


def tidied(case):
    lines = case['quote'].split('\n')
    span = {'value': case['description'], 'first_line': 1, 'last_line': len(lines), 'not_stated_reason': None}
    part = {**funding(1, 'x', kind=case['kind'], relationship=case['relationship'], status=case['status']), 'description': span,
            'funding_relationship': {**span, 'value': case['relationship']}, case['field']: {**span, 'value': case['claim']}}
    return settle(lines, funding=[part])[0].funding[0]


@pytest.mark.parametrize('case', REMOVED, ids=lambda c: f"{c['record']}:{c['component']}:{c['field']}")
def test_real_an_answer_the_page_supports_is_no_longer_removed(case):
    item = tidied(case)
    if case['expected'] == 'kept':
        assert getattr(item, case['field']).value == case['claim'] and getattr(item, case['field']).first_line is not None
    else:  # help towards a cost stays a benefit, shown as partly covered
        assert (item.status.value, item.coverage.value) == ('partial', None) and item.description.value


@pytest.mark.parametrize('claim, line, verdict', [
    ('full tuition', 'Partial tuition fees are covered.', 'limited'), ('full tuition', 'Exemption of 50% of tuition fees', 'limited'),
    ('full tuition', 'Exemption from the tuition fee differential', 'limited'), ('full tuition', 'The full tuition fee is not covered.', 'denied'),
    ('full tuition', 'Up to $5,000 of tuition', 'limited'), ('full tuition', 'The award helps with tuition fees.', 'limited'),
    ('flights', 'Airfare up to $2,000.', 'limited'), ('flights', 'A one-way airfare.', 'limited'),
    ('flights', 'A contribution towards airfare.', 'limited'), ('flights', 'Airfare is not included.', 'denied'),
    ('living costs', 'A top-up living allowance stipend.', 'limited'), ('living costs', 'Living costs are not covered.', 'denied'),
    ('full tuition', '50 % de la matrícula', 'limited')])
def test_a_limit_or_denial_of_this_benefit_is_still_caught(claim, line, verdict):
    assert contradiction('coverage', claim, line) == verdict


@pytest.mark.parametrize('claim, line', [
    ('full tuition', 'Full fees are covered, and Scholars are not liable to pay for any part of the tuition fee.'),
    ('full tuition', '100% tuition fees for up to 14 research periods.'), ('flights', 'Return airfare (fares for dependants are not reimbursed)'),
    ('full tuition', 'Full tuition fees; partial help with accommodation'), ('living costs', 'A stipend of up to $30,000; tuition is not covered'),
    ('full tuition', '$24,000 stipend plus full tuition coverage'), ('flights', '往復航空券'), ('full tuition', 'الإعفاء من الرسوم الدراسية'), ('living costs', 'Miesięczne stypendium')])
def test_a_limit_on_something_else_or_another_language_is_left_to_the_checker(claim, line):
    assert contradiction('coverage', claim, line) is None


def test_the_checker_is_asked_what_a_cover_claim_means_and_its_no_holds_the_record():
    from app.publication.candidate import ExtractionProposal, extract_candidate
    from app.publication.contracts import SourceSnapshot
    from app.publication.draft import Draft, compile_draft
    from tests.test_model_pass import IDENTITY, SNAPSHOT
    page = SourceSnapshot(**{**SNAPSHOT.model_dump(), 'body': SNAPSHOT.body + '\nMatrícula y pensión pagadas.'})
    part = {**draft()['funding'][0], 'id': 'fees', 'kind': 'tuition', 'description': stated('Enrolment and study fees are paid.', 6)
            , 'amount': silent(), 'period': silent(), 'conditions': silent(), 'coverage': stated('full tuition', 6),
            'funding_relationship': stated('tuition_reduction', 6)}
    for field in ('description', 'coverage', 'funding_relationship'):
        part[field].update(first_line=6, last_line=6)
    made = compile_draft(Draft.model_validate(draft(funding=[part])), [page], IDENTITY)
    candidate = extract_candidate(ExtractionProposal.model_validate(made), {page.id: page}).model_dump(mode='json')
    claims = build_checklist(candidate, [page])[0]['claims']
    asked = next(c for c in claims if 'coverage' in c['claim'])
    assert 'WHOLE tuition' in asked['question'] and asked['quoted_lines'] == 'Matrícula y pensión pagadas.'
    assert 'by meaning in the language of the page' in CHECK_INSTRUCTIONS and 'upfront_cost' in CHECK_INSTRUCTIONS


def test_a_closed_round_is_shown_as_closed_and_never_as_open():
    entry = lambda label: Round(id='r-one', label=label, route='Apply online')
    show = lambda label: public_record(sample_record().model_copy(update={'rounds': (entry(label),)}),
                                       SimpleNamespace(facts=MaterialFacts(facts=())), datetime(2026, 12, 23, tzinfo=UTC))
    closed, usual = show('2025-26 round (closed)'), show('2025-26 round')
    assert closed.rounds[0].status == 'Closed' and 'closed' in closed.deadline.note
    assert usual.rounds[0].status == 'Confirm with provider'


@pytest.mark.parametrize('line, amount, claimed, expected', [
    ('Stipend at the rate of £1,712 per month', '1712', 'GBP', 'GBP'), ('Stipend at the rate of £1,712 per month', '1712', None, 'GBP'),
    ('Scholarship | ¥117,000 per month', '117000', 'JPY', 'JPY'), ('Scholarship | ¥117,000 per month', '117000', None, None),
    ('US $600 travel allowance for each trip', '600', 'USD', 'USD'),
    ('Annual stipend of HK$337,200 (approximately US$43,230)', '337200', 'HKD', 'HKD'),
    ('Annual stipend of HK$337,200 (approximately US$43,230)', '337200', None, None),
    ('Stipend of 80,000 Ft (about €200)', '80,000', 'HUF', None), ('A stipend of $5,000', '5000', 'CAD', None)])
def test_a_printed_currency_is_kept_and_never_swapped_or_guessed(line, amount, claimed, expected):
    part = {**funding(1, 'Monthly stipend.'), 'amount': stated(amount, 1),
            'currency': stated(claimed, 1) if claimed else silent()}
    assert settle([line], funding=[part])[0].funding[0].currency.value == expected


@pytest.mark.parametrize('kind, relation, said, line, expected', [
    ('living_support', 'grant', 'living allowance', 'A living allowance', 'living costs'), ('travel', 'grant', 'Airfare', 'Return air travel', 'flights'),
    ('tuition', 'tuition_reduction', 'Full tuition', 'Full tuition fees', 'full tuition'), ('tuition', 'tuition_reduction', 'partial tuition', 'Tuition support', None),
    ('travel', 'grant', 'partial airfare', 'Air travel', None), ('insurance', 'grant', 'insurance', 'Insurance', None)])
def test_a_paraphrased_cover_value_is_normalised_not_removed(kind, relation, said, line, expected):
    part = {**funding(1, line, kind=kind, relationship=relation), 'coverage': stated(said, 1)}
    assert settle([line], funding=[part])[0].funding[0].coverage.value == expected


def test_a_cost_the_student_pays_is_not_asked_how_its_money_is_given():
    from app.publication.facts import not_applicable
    costs = {'component:tuition-not-covered'}
    assert not_applicable('component:tuition-not-covered', 'funding_relationship', set(), set(), costs)
    assert not not_applicable('component:tuition-not-covered', 'amount', set(), set(), costs)
    assert not not_applicable('component:stipend', 'funding_relationship', set(), set(), costs)


def test_a_stipend_beside_money_for_the_institution_is_not_deleted():
    line = '$37,000 stipend plus $16,000 cost of education (COE) paid to the institution for each year of funding support.'
    stipend = {**funding(1, 'Stipend', kind='living_support'), 'id': 'stipend', 'amount': stated('37000', 1)}
    fees = {**funding(1, 'Fees', kind='tuition', relationship='tuition_reduction'), 'id': 'fees', 'amount': stated('16000', 1)}
    assert [f.id for f in settle([line], funding=[stipend, fees])[0].funding] == ['stipend', 'fees']
    overhead = {**funding(1, 'Overhead', kind='other'), 'id': 'overhead', 'amount': stated('16000', 1)}
    assert [f.id for f in settle([line], funding=[stipend, overhead])[0].funding] == ['stipend']
    from app.publication.semantics import paid_to_others  # the gate uses the same rule
    assert paid_to_others(line, 16000) and not paid_to_others(line, 37000) and not paid_to_others(line)
    assert paid_to_others('$1,500 is paid to the department.') and paid_to_others('$1,500 is paid to the department.', 1500)


@pytest.mark.parametrize('label, later', [('Third Stage registration deadline', True), ('Final stage interviews', True),
                                          ('Stage 3', True), ('First stage registration', False), ('Registration deadline', False)])
def test_every_stage_after_the_first_is_a_later_step(label, later):
    from app.publication.meaning import is_later_step as _is_later_step
    assert _is_later_step(label, 'scholarship') is later
