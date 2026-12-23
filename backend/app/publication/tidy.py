"""Bookkeeping code can do from the page itself, before a draft is judged.

Half of all first drafts were sent back for things that need no reading: the
currency of a table stands in the note under it, the period in the heading of
the amount's own column, a quote is off by one line. Asking a model again costs
a full call and can break what was right. Each step here only points at words on
the page or withdraws a claim; it never adds a value the page does not print,
and the checker and the gate still judge every result.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from app.domain.enums import FundingComponentKind, FundingStatus
from app.publication.meaning import CLOSED_LABEL, NOT_OPEN, dates_in, today
from app.publication.semantics import (
    AWARDED_EVERY, MANDATORY, PER_TIME, WHEN_TO_APPLY, PREFERENCE, SAYS_ESTIMATE, marked_estimate, paid_to_others, sentences,
)
from app.publication.values import amount_in_text, contradiction, number, value_in_text

if TYPE_CHECKING:
    from app.publication.draft import Draft, DraftFunding, Stated

CURRENCIES = ('CAD', 'AUD', 'EUR', 'USD', 'GBP', 'HKD', 'NZD', 'JPY', 'CNY')
YEAR = re.compile(r'\b20\d{2}(?:\s?[-–/]\s?(?:20)?\d{2})?\b')
PERIOD_HEADING = re.compile(r'\b(?:per|par|year|yearly|annual|année|month|mois|term|trimestre|semester|session|crédit|credit)\b', re.I)
MONEY = re.compile(r'[$€£]\s?\d|\d\s?[$€£]|\b(?:CAD|AUD|EUR|USD)\s?\$?\s?\d')
ALL_AMOUNTS = re.compile(r'\b(?:all (?:the )?(?:amounts|figures|values)|tous les montants|les montants indiqués)\b', re.I)
NEARBY = 4
COVERAGE = {'tuition': 'full tuition', 'living_support': 'living costs', 'travel': 'flights'}

FLIGHT = re.compile(r'\b(?:airfares?|flights?|air tickets?)\b', re.I)
LIMITED = re.compile(r'\b(?:up to|at most|max(?:imum)?|capped?|contribut\w+|towards?|one[- ]way|half|part(?:ial(?:ly)?)?|subsid\w+|may|not|no|exclud\w+)\b|%|[$€£]\s?\d', re.I)


class _Page:
    def __init__(self, lines) -> None:
        self.lines = lines  # (snapshot, text), numbered as the model sees them

    def text(self, first: int | None, last: int | None) -> str:
        if first is None or not 0 <= first < len(self.lines):
            return ''
        return '\n'.join(text for _, text in self.lines[first:(first if last is None else last) + 1])

    def same_page(self, left: int, right: int) -> bool:
        return 0 <= right < len(self.lines) and self.lines[left][0].id == self.lines[right][0].id

    def table(self, at: int) -> tuple[int, int]:
        top = bottom = at
        while self.same_page(at, top - 1) and '|' in self.lines[top - 1][1]:
            top -= 1
        while self.same_page(at, bottom + 1) and '|' in self.lines[bottom + 1][1]:
            bottom += 1
        return top, bottom


def _point(field: Stated, line: int, value: str | None = None) -> None:
    field.first_line = field.last_line = line
    field.not_stated_reason = None
    if value is not None:
        field.value = value


def _withdraw(field: Stated, reason: str) -> None:
    field.value = field.first_line = field.last_line = None
    field.not_stated_reason = reason


def _locate(page: _Page, field: Stated, siblings: list[Stated]) -> None:
    """Words given without lines: the one line that prints them, or the lines the rest of the item cites.

    The checker still reads the words against whatever lines are found here.
    """

    if not field.value or field.first_line is not None:
        return
    wanted = ' '.join(field.value.casefold().split())
    exact = [i for i, (_, text) in enumerate(page.lines) if wanted in ' '.join(text.casefold().split())]
    if len(exact) == 1:
        _point(field, exact[0])
        return
    cited = [f for f in siblings if f is not field and f.value and f.first_line is not None]
    if cited:
        first, last = min(f.first_line for f in cited), max(f.last_line if f.last_line is not None else f.first_line for f in cited)
        if last - first < 40 and 0 <= first <= last < len(page.lines) and page.same_page(first, last):
            field.first_line, field.last_line, field.not_stated_reason = first, last, None


def _relocate(page: _Page, kind: str, field: Stated) -> None:
    """A verbatim value cited a few lines off: point at the one nearby line that prints it."""

    if not field.value or field.first_line is None or not 0 <= field.first_line < len(page.lines):
        return
    if value_in_text(kind, field.value, page.text(field.first_line, field.last_line)):
        return
    last = field.last_line if field.last_line is not None else field.first_line
    near = [i for i in range(field.first_line - NEARBY, last + NEARBY + 1)
            if page.same_page(field.first_line, i) and value_in_text(kind, field.value, page.lines[i][1])]
    if len(near) == 1:
        _point(field, near[0])


def _amount_line(page: _Page, field: Stated) -> int | None:
    try:
        value = number(re.sub(r'[$€£]|[A-Z]{1,3}\b', '', field.value or ''))
    except ArithmeticError:
        return None
    if field.first_line is None or not 0 <= field.first_line < len(page.lines):
        return None
    last = field.last_line if field.last_line is not None else field.first_line
    found = [i for i in range(field.first_line, min(last + 1, len(page.lines))) if amount_in_text(value, page.lines[i][1])]
    return found[0] if len(found) == 1 else None


def _money(page: _Page, item: DraftFunding) -> None:
    """Currency, year and period from the amount's own line, column heading or table note."""

    at = _amount_line(page, item.amount)
    if at is None:
        return
    line = page.lines[at][1]
    notes = []
    if '|' in line:
        top, bottom = page.table(at)
        notes = [i for i in (top - 1, bottom + 1) if page.same_page(at, i) and not MONEY.search(page.lines[i][1])]
        value = number(re.sub(r'[$€£]|[A-Z]{1,3}\b', '', item.amount.value))
        column = next((i for i, cell in enumerate(line.split('|')) if amount_in_text(value, cell)), None)
        heading = [cell.strip() for cell in page.lines[top][1].split('|')]
        if top < at and column is not None and len(heading) == len(line.split('|')) and PERIOD_HEADING.search(heading[column]) \
                and not MONEY.search(page.lines[top][1]) and not (item.period.value and value_in_text('period', item.period.value, line)):
            _point(item.period, top, heading[column])
    notes += [i for i in range(len(page.lines)) if page.same_page(at, i) and ALL_AMOUNTS.search(page.lines[i][1])]

    named = lambda i: [c for c in CURRENCIES if value_in_text('currency', c, page.lines[i][1])]
    if not (item.currency.value and value_in_text('currency', item.currency.value, page.text(item.currency.first_line, item.currency.last_line))):
        found = next(((i, named(i)[0]) for i in [at, *notes] if len(named(i)) == 1), None)
        if found and item.currency.value in (None, found[1]):  # never swap one currency for another
            _point(item.currency, *found)
        elif item.currency.value:
            _withdraw(item.currency, 'The source prints no currency name for this figure.')

    oldest = page.lines[at][0].retrieved_at.year - 1
    years = lambda i: list(dict.fromkeys(y for y in YEAR.findall(page.lines[i][1]) if int(y[:4]) >= oldest))
    stated = item.rate_year.value and value_in_text('rate_year', item.rate_year.value, page.text(item.rate_year.first_line, item.rate_year.last_line))
    if not stated or (item.rate_year.first_line not in (at, *notes)):
        for i in ([at] if years(at) else notes):
            if len(years(i)) == 1:
                _point(item.rate_year, i, years(i)[0])
                break


def _extent(page: _Page, item: DraftFunding) -> None:
    """A named allowance is at least partly described; a plain airfare is described in full."""

    if item.status.value == 'specified' or not item.description.value:
        return
    said, quote = item.description.value, page.text(item.description.first_line, item.description.last_line)
    if item.kind.value == 'living_support' and item.status.value == 'unspecified' and not item.coverage.value:
        if value_in_text('coverage', 'living costs', said) and value_in_text('coverage', 'living costs', quote):
            item.status = FundingStatus.PARTIAL
    elif item.kind.value == 'travel' and not item.conditions.value:
        named = [part for part in re.split(r'[,;\n]|\.\s', quote) if FLIGHT.search(part)]
        if FLIGHT.search(said) and named and not any(LIMITED.search(part) for part in (said, *named)):
            item.status = FundingStatus.SPECIFIED


def _funding(page: _Page, item: DraftFunding) -> None:
    fields = [item.description, item.conditions, item.amount, item.currency, item.period, item.rate_year, item.coverage, item.funding_relationship]
    for field in fields:
        _locate(page, field, fields)
    if item.period.value and re.search(r'\b20\d\d\b', item.period.value) and not item.rate_year.value:
        _withdraw(item.period, 'The page gives the academic year of the award, not how often it is paid.')
    _extent(page, item)
    quote = page.text(item.description.first_line, item.description.last_line)
    if not item.funding_relationship.value and quote and 'loan' not in quote.casefold():
        for relation in (('tuition_reduction',) if item.kind.value == 'tuition' else ('grant',)):
            if value_in_text('funding_relationship', relation, quote):
                item.funding_relationship.value = relation
                item.funding_relationship.first_line = item.description.first_line
                item.funding_relationship.last_line = item.description.last_line
                item.funding_relationship.not_stated_reason = None
    stated = item.funding_relationship
    if stated.value and not value_in_text('funding_relationship', stated.value, page.text(stated.first_line, stated.last_line)):
        # Right word, wrong line: the benefit's own lines may say it. If not, it is not claimed.
        for other in (item.description, item.amount, item.conditions):
            if value_in_text('funding_relationship', stated.value, page.text(other.first_line, other.last_line)):
                stated.first_line, stated.last_line = other.first_line, other.last_line
                break
        else:
            # Unfamiliar wording or language is not an error: the checker judges it.
            if contradiction('funding_relationship', stated.value, page.text(stated.first_line, stated.last_line)):
                _withdraw(stated, 'The source says that this money is repaid.')
    if item.coverage.value:
        # Each kind of benefit has one cover value; a paraphrase of it is not a different claim.
        only = COVERAGE.get(item.kind.value)
        if only and (item.coverage.value.casefold() == only or item.kind.value != 'tuition' and not LIMITED.search(item.coverage.value)):
            item.coverage.value = only
        lines = page.text(item.coverage.first_line, item.coverage.last_line)
        against = contradiction('coverage', item.coverage.value, lines)
        if item.coverage.value != COVERAGE.get(item.kind.value) or item.funding_relationship.value in ('loan', 'employment'):
            _withdraw(item.coverage, 'Cover does not apply to this kind of benefit.')
        elif against or item.status.value == 'partial':
            # Kept as a benefit, shown as partly covered with its own description.
            _withdraw(item.coverage, 'The source limits this cover.' if against != 'denied' else 'The source says that this cost is not covered.')
            if against == 'limited' and not item.amount.value:
                item.status = FundingStatus.PARTIAL
        elif item.status.value == 'unspecified':
            item.status = FundingStatus.SPECIFIED  # the claimed cover is its extent
    elif item.status.value == 'specified' and item.funding_relationship.value == 'grant' and item.kind.value in ('living_support', 'travel'):
        # Both the benefit and its own line name the cost; the checker still judges the claim.
        name, at = COVERAGE[item.kind.value], item.description
        if at.value and not re.search(r'\btop[- ]?up|\bsupplement', at.value, re.I) and value_in_text('coverage', name, at.value) and value_in_text('coverage', name, page.text(at.first_line, at.last_line)):
            item.coverage.value, item.coverage.not_stated_reason = name, None
            item.coverage.first_line, item.coverage.last_line = at.first_line, at.last_line
    if item.period.value:
        said = sentences(page.text(item.period.first_line, item.period.last_line))
        if any(m['often'].casefold() in item.period.value.casefold() and not PER_TIME.search(f'{s[:m.start()]} {s[m.end():]}')
               for s in said for m in AWARDED_EVERY.finditer(s)):
            _withdraw(item.period, 'The source says how often awards are made, not how often one is paid.')
    if not item.amount.value:
        if item.rate_year.value:
            _withdraw(item.rate_year, 'No single amount is stated.')
        if item.currency.value:
            _withdraw(item.currency, 'No single amount is stated.')
        return
    _relocate(page, 'amount', item.amount)
    _money(page, item)


# Words that say what the money is for. Without one, an English page has not called it money for living.
FOR_LIVING = re.compile(r'\b(?:living|stipends?|subsist\w*|maintenance|allowances?|accommodation|housing|food|meals|rent|board|cost of li\w+)\b', re.I)
ENGLISH = re.compile(r'\b(?:the|of|for|and|with|will|to)\b', re.I)


def _unstated_purpose(page: _Page, item: DraftFunding) -> None:
    """Money whose purpose the page does not give is shown as such, not as living support."""

    fields = (item.description, item.amount, item.conditions)
    quote = ' '.join(page.text(f.first_line, f.last_line) for f in fields if f.value)
    if item.kind.value == 'living_support' and len(ENGLISH.findall(quote)) > 1 and not FOR_LIVING.search(quote):
        item.kind = FundingComponentKind.OTHER
        if item.coverage.value:
            _withdraw(item.coverage, 'The source does not say what the money is for.')


def _says_nothing(item: DraftFunding) -> bool:
    return not (item.description.value or item.amount.value or item.conditions.value)


def _paid_to_others(page: _Page, item: DraftFunding) -> bool:
    field = item.amount if item.amount.value else item.description
    said, value = sentences(page.text(field.first_line, field.last_line)), None
    if item.amount.value:
        try:
            value = number(re.sub(r'[$€£]|[A-Z]{1,3}\b', '', item.amount.value))
            said = [s for s in said if amount_in_text(value, s)]
        except ArithmeticError:
            return False
    return (item.kind.value != 'tuition' and item.funding_relationship.value != 'tuition_reduction' and bool(said)
            and all(paid_to_others(s, value) for s in said))


def tidy(draft: Draft, lines) -> Draft:
    """A copy of the draft with its bookkeeping settled from the page."""

    draft = draft.model_copy(deep=True)
    page = _Page(lines)
    kept = [item for item in draft.funding if not _paid_to_others(page, item) and not _says_nothing(item)]
    if kept:  # leaving out money that is not the student's; never the whole award
        draft.funding = kept
    for item in draft.funding:
        _unstated_purpose(page, item)
        _funding(page, item)
    for entry in draft.rounds:
        fields = [entry.label, entry.intake, entry.application_route, entry.deadline, entry.stage]
        for field in fields:
            _locate(page, field, fields)
        if entry.intake.value and WHEN_TO_APPLY.search(page.text(entry.intake.first_line, entry.intake.last_line)):
            _withdraw(entry.intake, 'The source gives this as when to apply, not when study starts.')
        for kind in ('deadline', 'intake', 'application_route'):
            _relocate(page, kind, getattr(entry, kind))
        value, at = entry.deadline.value, entry.deadline.first_line
        if value and entry.label.value and at is not None and 0 <= at < len(page.lines) and not SAYS_ESTIMATE.search(f'{entry.label.value} {value}'):
            row = next((t for t in page.text(at, entry.deadline.last_line).split('\n') if value.casefold() in t.casefold()), '')
            if row and marked_estimate(row.strip(), value, page.lines[at][0].body):
                entry.label.value = f'{entry.label.value.rstrip(" *^†‡")} (estimated date)'
        # A page that is "not currently open" with a closing day in the past has closed this round.
        over = dates_in(value or '')
        if entry.label.value and over and max(over) < today() and not CLOSED_LABEL.search(entry.label.value) \
                and any(NOT_OPEN.search(text) for snapshot, text in page.lines if at is not None and 0 <= at < len(page.lines) and snapshot.id == page.lines[at][0].id):
            entry.label.value = f'{entry.label.value.rstrip()} (closed)'
    for rule in draft.eligibility:
        quote = page.text(rule.first_line, rule.last_line)
        if rule.blocking and PREFERENCE.search(quote) and PREFERENCE.search(rule.requirement) and not MANDATORY.search(quote):
            rule.blocking = False
    return draft


__all__ = ['tidy']
