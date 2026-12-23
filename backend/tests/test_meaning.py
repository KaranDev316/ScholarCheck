"""Mistakes found by hand in 61 checked proposals (December 2026), as short cases.

Every wording is from an official page; the names in the test ids are the awards.
"""
from datetime import date
from types import SimpleNamespace as N

import pytest

from app.publication.meaning import cover, dates_in, funding_class, is_concrete, is_later_step, is_limited, opening_day, plain


def part(kind, text, *conditions, status='specified', amount=None):
    k = N(value=kind)
    return N(id='x', kind=k, status=N(value=status), description=text, amount=amount, conditions=conditions)


def state(kind, text, *conditions, words='', status='specified'):
    return cover([part(kind, text, *conditions, status=status)], kind, {'x'}, ' '.join([text, *conditions, words]))[0]


@pytest.mark.parametrize('kind, text, conditions, expected', [
    pytest.param('living_support', 'Monthly stipend of HUF 43,700', ('These provisions are only a contribution to the living expenses; they do not fully cover them.',), 'partial', id='stipendium-hungaricum'),
    pytest.param('living_support', 'The scholarship provides a monthly stipend.', ('Food and accommodation costs must be covered by the student.',), 'partial', id='open-doors'),
    pytest.param('living_support', 'A fortnightly contribution to basic living expenses', (), 'partial', id='australia-awards'),
    pytest.param('living_support', 'A living allowance is generally included in scholarship support', (), 'partial', id='qatar'),
    pytest.param('living_support', 'Covers living expenses under Category A (Full Scholarship).', (), 'partial', id='shanghai'),
    pytest.param('living_support', 'Maintenance stipend of £1,378 per month', ('Where a university intends to run a UK residential programme as part of the course',), 'partial', id='commonwealth-distance-learning'),
    pytest.param('travel', 'Annual conference and research-related travel allowance', (), 'unspecified', id='hong-kong-phd'),
    pytest.param('travel', 'Local transport to classes', (), 'unspecified', id='qatar-local-transport'),
    pytest.param('travel', 'Annual round-trip flight tickets for External Fixed Scholarship recipients.', (), 'partial', id='saudi'),
    pytest.param('tuition', 'Tuition fees at public universities are fully waived.', (), 'partial', id='banach'),
    pytest.param('living_support', 'Stipend of £1,712 per month', ('Extensions may be offered in some circumstances.',), 'stated', id='commonwealth-phd'),
    pytest.param('travel', 'Return economy airfare', (), 'stated', id='queen-elizabeth'),
])
def test_cover_is_never_stronger_than_the_page(kind, text, conditions, expected):
    assert state(kind, text, *conditions) == expected


def test_a_named_benefit_without_a_confirmed_extent_is_some_support():
    assert state('tuition', 'Tuition fees', status='unspecified') == 'partial'
    assert state('tuition', 'The page does not state whether tuition is covered.', status='unspecified') == 'unspecified'


def test_the_funding_class_uses_checked_cover_only():
    known = lambda t, l, f: {'tuition': t, 'living_costs': l, 'flights': f}
    assert funding_class(known('stated', 'stated', 'stated'), False, False) == 'Fully funded'
    assert funding_class(known('stated', 'stated', 'unspecified'), False, False) == 'Tuition + stipend'
    assert funding_class(known('stated', 'partial', 'stated'), False, True) == 'Partial funding'
    assert funding_class(known('stated', 'partial', 'stated'), False, False) is None  # the extent is not confirmed
    assert funding_class(known('stated', 'stated', 'stated'), True, False) == 'Variable funding'
    assert funding_class(known('unspecified', 'stated', 'unspecified'), False, False) == 'Stipend'
    assert funding_class(known('unspecified', 'unspecified', 'unspecified'), False, False) is None


def test_a_time_limit_is_not_a_limit_on_the_money():
    assert not is_limited(part('living_support', 'Monthly stipend for up to four years'))
    assert is_limited(part('tuition', 'Up to $3,200 per year toward tuition fees'))


@pytest.mark.parametrize('label, stage, quote, later', [
    pytest.param("Bachelor's diploma deadline for applicants who have not yet graduated", 'scholarship', '', True, id='banach'),
    pytest.param('Application status checking period', 'scholarship', '', True, id='malaysia-mis'),
    pytest.param('Master’s and Doctoral Extension Support', 'scholarship', '', True, id='nrf-doctoral'),
    pytest.param('Round 1', 'scholarship', 'A degree must be obtained by 15 July 2026', True, id='diploma-date'),
    pytest.param('First-time Doctoral', 'scholarship', 'First-time Doctoral | 3 July 2026', False, id='nrf-first-time'),
])
def test_only_a_date_to_apply_by_is_the_deadline(label, stage, quote, later):
    assert is_later_step(label, stage, quote) is later


@pytest.mark.parametrize('said, shown', [
    ('€5.375 or €10.750', '€5,375 or €10,750'), ('€1.400,50 per month', '€1,400.50 per month'), ('€12.50 per hour', '€12.50 per hour'),
    ('a maximum of 120.000 pesos', 'a maximum of 120,000 pesos'),
    ('open to some countries, but the provided source lines do not list those countries', 'open to some countries; the official page links to the list'),
    ('The source does not state the amount.', 'The official page does not state the amount.'),
])
def test_public_wording(said, shown):
    assert plain(said) == shown


def test_a_benefit_must_name_something():
    assert not is_concrete(part('other', 'A scholarship award; the source does not state what it covers or its value.'))
    assert not is_concrete(part('other', 'A Fulbright scholarship for graduate study and research in the United States; the page does not state its value.'))
    assert is_concrete(part('other', 'Medical insurance')) and is_concrete(part('tuition', 'Tuition fees'))


def test_opening_days_are_read_beside_the_closing_day():
    window = 'Application Window #1: January 18 to February 26, 2027'
    assert dates_in(window) == [date(2027, 2, 26)]
    assert opening_day(window, date(2027, 2, 26)) == date(2027, 1, 18)
    assert opening_day('Applications close on 26 February 2027', date(2027, 2, 26)) is None


def rounds(*items):
    from app.models.public import PublicRound
    return [PublicRound.model_construct(note=None, id=str(i), round=label, closes_on=closes, date_as_published=shown, status=status, later_step=later)
            for i, (label, shown, closes, status, later) in enumerate(items)]


@pytest.mark.parametrize('items, quotes, state', [
    pytest.param([('Applications', '5 February 2027', '2027-02-05', 'Listed', False)], {'0': 'Applications are open until 5 February 2027'}, 'open', id='open'),
    pytest.param([('Applications', '5 February 2027', '2027-02-05', 'Listed', False)], {'0': 'Applications: 10 January 2027 to 5 February 2027'}, 'upcoming', id='opens later'),
    pytest.param([('Applications', '5 February 2027', '2027-02-05', 'Listed', False)], {'0': 'Deadline 5 February 2027'}, 'unconfirmed', id='no opening day'),
    pytest.param([('Applications', '1 November 2026', '2026-11-01', 'Listed', False)], {'0': 'Deadline 1 November 2026'}, 'next_round_not_announced', id='open-doors'),
    pytest.param([('Applications', 'Not stated', None, 'Closed', False)], {'0': 'Concurso concluido'}, 'closed', id='beca-generacion'),
    pytest.param([('Call 2027-2028', '18 September 2026', '2026-09-18', 'Listed', False), ('Next call: August 2027', 'Not stated', None, 'Listed', False)], {}, 'closed', id='ares'),
    pytest.param([('Applications', 'Not stated', None, 'Listed', False)], {'0': 'See the site'}, 'unconfirmed', id='nothing said'),
    pytest.param([('Interview', '5 February 2027', '2027-02-05', 'Listed', True)], {}, 'unconfirmed', id='later step only'),
])
def test_the_application_status_says_only_what_the_page_supports(monkeypatch, items, quotes, state):
    from types import SimpleNamespace

    from app.models import public
    monkeypatch.setattr(public.meaning, 'today', lambda: date(2026, 12, 23))
    shown = public._status(SimpleNamespace(summary='An award.'), rounds(*items), quotes, False)
    assert shown.state == state, shown.note
    assert public._status(SimpleNamespace(summary='An award.'), rounds(*items), quotes, True).state == 'unconfirmed'
