"""Explicit public allowlist. No evidence, snapshots or revision metadata."""
from datetime import datetime, timezone
import re
from typing import Literal
from pydantic import Field
from app.domain.models import VARIES, DomainModel, OfficialLinks as InternalLinks
from app.publication.facts import MaterialFacts, FactState
from app.publication.semantics import LATER_PAPERS, LATER_STAGE

class Coverage(DomainModel):
    # partial: the award helps with this cost, but its full cover is not stated.
    state: Literal['stated', 'partial', 'unspecified'] = 'unspecified'
    detail: str | None = None

class FundingCoverage(DomainModel):
    tuition: Coverage = Coverage()
    living_costs: Coverage = Coverage()
    flights: Coverage = Coverage()

class Component(DomainModel):
    id: str
    label: str
    state: Literal['stated', 'unspecified']
    amount: str | None = None
    currency: str | None = None
    basis: str | None = None
    note: str | None = None
    conditions: tuple[str, ...] = ()

class Eligibility(DomainModel):
    id: str
    statement: str
    state: Literal['stated'] = 'stated'

class PublicRound(DomainModel):
    id: str
    round: str
    date_as_published: str
    status: str
    note: str
    closes_on: str | None = None  # the complete date, when the source prints one
    later_step: bool = False  # a nomination, second stage or document date, not "apply by"

class Application(DomainModel):
    kind: Literal['confirm'] = 'confirm'
    note: str

class Links(DomainModel):
    summary: str
    requirements: str
    portal: str

class SourceCheck(DomainModel):
    # changed: the page differs now and the new text is not confirmed yet.
    # under_review: our own newer rules object to a detail of this record.
    # unconfirmed: the page could not be read lately.
    checked_at: str
    result: Literal['matches', 'changed', 'unconfirmed', 'under_review'] = 'matches'

class Headline(DomainModel):
    component: str
    amount: str
    currency: str | None = None
    basis: str

class PublicDeadline(DomainModel):
    type: Literal['fixed', 'varies', 'rolling', 'unknown']
    date: str | None = None
    note: str | None = None
    source_url: str | None = None

class PublicOpportunity(DomainModel):
    id: str
    title: str
    provider: str
    country: str  # one line for a card
    countries: tuple[str, ...]  # what the country filter matches
    levels: tuple[str, ...]
    summary: str
    tags: tuple[str, ...] = ()
    currency: str | None = None
    headline: Headline | None = None
    deadline: PublicDeadline | None = None
    coverage: FundingCoverage
    funding_type: str | None = None
    components: tuple[Component, ...]
    eligibility: tuple[Eligibility, ...]
    rounds: tuple[PublicRound, ...]
    application: Application
    links: Links
    source_check: SourceCheck

class CatalogueResponse(DomainModel):
    records: tuple[PublicOpportunity, ...]
    total: int
    offset: int
    limit: int

COUNTRIES = {
    'CA': 'Canada', 'AU': 'Australia', 'DE': 'Germany',
    'AT': 'Austria', 'AZ': 'Azerbaijan', 'BE': 'Belgium', 'BR': 'Brazil', 'CH': 'Switzerland',
    'CL': 'Chile', 'CN': 'China', 'DK': 'Denmark', 'EE': 'Estonia', 'FR': 'France',
    'GB': 'United Kingdom', 'HK': 'Hong Kong', 'HU': 'Hungary', 'ID': 'Indonesia', 'IE': 'Ireland',
    'JP': 'Japan', 'KR': 'South Korea', 'LV': 'Latvia', 'MY': 'Malaysia', 'NG': 'Nigeria',
    'NL': 'Netherlands', 'NZ': 'New Zealand', 'PE': 'Peru', 'PL': 'Poland', 'PT': 'Portugal',
    'QA': 'Qatar', 'RS': 'Serbia', 'RU': 'Russia', 'SA': 'Saudi Arabia', 'SG': 'Singapore',
    'TH': 'Thailand', 'TR': 'Türkiye', 'US': 'United States', 'ZA': 'South Africa',
    'GH': 'Ghana', 'JM': 'Jamaica', 'KE': 'Kenya', 'LK': 'Sri Lanka', 'LS': 'Lesotho', 'SZ': 'Eswatini', 'UG': 'Uganda',
}
MULTIPLE = 'Multiple countries'
LEVELS = {'doctoral': 'PhD', 'bachelor': "Bachelor's", 'research_master': "Master's", 'taught_master': "Master's"}


FULL_DATE = re.compile(r'\b(?:(\d{1,2})(?:st|nd|rd|th)? ([A-Za-z]{3,9})\.?,? (\d{4})|([A-Za-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4}))\b')
TENTATIVE = re.compile(r'\b(?:likely|estimated?|approximate(?:ly)?|expected|tentative|tbc|usually)\b', re.I)


def _parse_iso_deadline(text: str | None) -> str | None:
    """The one complete date a published deadline states; a tentative or partial one is not fixed."""
    if not text or TENTATIVE.search(text):
        return None
    found = set()
    for d1, m1, y1, m2, d2, y2 in FULL_DATE.findall(text):
        for fmt in ('%d %b %Y', '%d %B %Y'):
            try:
                month = (m1 or m2)
                month = 'Sep' if month.casefold() == 'sept' else month
                found.add(datetime.strptime(f'{d1 or d2} {month} {y1 or y2}', fmt).date().isoformat())
            except ValueError:
                continue
    return found.pop() if len(found) == 1 else None


# A date for a step after applying. It belongs in the list of rounds, never in the
# one line a student reads as "apply by".
LATER_STEP = re.compile(r'\b(?:nominations?|supporting documents)\b', re.I)


CLOSED = re.compile(r'\(closed\)\s*$', re.I)


def _is_later_step(label: str, stage: str | None) -> bool:
    return stage == 'nomination' or any(p.search(label) for p in (LATER_STEP, LATER_STAGE, LATER_PAPERS))


# "Fall 2026 entry": only terms whose start is the same everywhere this catalogue covers.
ENTRY_TERM = re.compile(r'\b(fall|autumn|january|february|march|april|may|june|july|august|september|october)\s+(20\d{2})\b', re.I)


def _started_entry(text: str) -> str | None:
    """The one entry term a round names, when that term has already begun."""
    terms = {(m.group(1).casefold(), int(m.group(2))): m.group(0) for m in ENTRY_TERM.finditer(text)}
    if len(terms) != 1:
        return None
    (term, year), said = next(iter(terms.items()))
    month = 9 if term in ('fall', 'autumn') else datetime.strptime(term, '%B').month
    today = datetime.now(timezone.utc).date()
    # The month after, so a term beginning late in its month is not called started early.
    return said if (today.year, today.month) > (year, month) else None


def _derive_deadline(record, rounds: list[PublicRound]) -> PublicDeadline:
    source_url = str(record.links.requirements_url)
    own = [r for r in rounds if not r.later_step]
    if own and all(r.status == 'Closed' for r in own):
        return PublicDeadline(type='varies', source_url=source_url, note=(
            'The official page says that applications are closed. Ask the provider about the next round.'))
    fixed_dates = sorted(
        iso for iso in (_parse_iso_deadline(r.date_as_published) for r in own) if iso
    )
    if fixed_dates:
        today = datetime.now(timezone.utc).date().isoformat()
        upcoming = [d for d in fixed_dates if d >= today]
        chosen = upcoming[0] if upcoming else fixed_dates[-1]
        return PublicDeadline(type='fixed', date=chosen, source_url=source_url)

    entries = {r.id: r.intake or '' for r in record.rounds}
    started = [_started_entry(entries.get(r.id, '')) for r in own]
    if started and all(started):
        return PublicDeadline(type='varies', source_url=source_url, note=(
            f'The official page describes {started[0]} entry, which has already started. Ask the provider about the next round.'))

    combined = ' '.join(f'{r.round} {r.note}' for r in rounds).casefold()
    if 'institution' in combined or re.search(r'(?:^|; )(?:university|nomination)(?: |$)', combined):
        return PublicDeadline(
            type='varies',
            note="Set by your institution. Confirm with your university's graduate office.",
            source_url=source_url,
        )
    said = list(dict.fromkeys(r.date_as_published for r in own if r.date_as_published != 'Not stated'))
    if said:
        quoted = '; '.join(f'“{date}”' for date in said)
        return PublicDeadline(type='varies', note=f'The official page says: {quoted}.', source_url=source_url)
    if 'rolling' in combined or 'ongoing' in combined:
        return PublicDeadline(type='rolling', note='Rolling intake.', source_url=source_url)
    return PublicDeadline(
        type='unknown',
        note='Confirm the deadline with the official provider.',
        source_url=source_url,
    )


def _countries(destinations) -> tuple[str, tuple[str, ...]]:
    """The short label and the filter names; a varying destination never claims a country."""
    names = tuple(MULTIPLE if code == VARIES else COUNTRIES.get(code, code) for code in destinations)
    return (', '.join(names) if len(names) <= 3 else MULTIPLE), names


def public_record(record, report, checked_at, source_state='matches'):
    facts = report.facts
    def value(key):
        fact = facts.find(key)
        return fact.value if fact and fact.state is FactState.STATED else None
    coverage = {}
    for field, expected, kind in [('tuition', 'full tuition', 'tuition'), ('living_costs', 'living costs', 'living_support'), ('flights', 'flights', 'travel')]:
        supported = any(c.kind.value == kind and c.status.value == 'specified' and value(f'component:{c.id}.coverage') == expected for c in record.funding_components)
        helps = next((c for c in record.funding_components if c.kind.value == kind and c.status.value != 'unspecified' and c.description), None)
        coverage[field] = (Coverage(state='stated') if supported else
                           Coverage(state='partial', detail=helps.description) if helps else Coverage())
    cov = FundingCoverage(**coverage)
    funding_type = ('Fully funded' if all(v.state == 'stated' for v in coverage.values()) else
                    'Tuition + stipend' if cov.tuition.state == cov.living_costs.state == 'stated' else
                    'Tuition' if cov.tuition.state == 'stated' else None)
    components = []
    for c in record.funding_components:
        year = value(f'component:{c.id}.rate_year')
        components.append(Component(id=c.id, label='Award component' if c.kind.value == 'other' else c.kind.value.replace('_', ' ').title(),
            state='unspecified' if c.status.value == 'unspecified' else 'stated',
            amount=(f'{c.amount:,f}' if c.amount is not None else None),
            currency=c.currency,
            basis='; '.join(x for x in [c.period, f'{year} rate' if year else None] if x) or None,
            note=c.description, conditions=c.conditions))
    rounds = []
    for r in record.rounds:
        deadline = value(f'round:{r.id}.deadline')
        stage = value(f'round:{r.id}.stage')
        # No year -> no inference of an open round. Client only ages complete dates.
        closes_on = _parse_iso_deadline(deadline)
        rounds.append(PublicRound(id=r.id, round=r.label, date_as_published=deadline or 'Not stated',
            status='Closed' if CLOSED.search(r.label) else 'Deadline published' if closes_on else 'Confirm with provider',
            note='; '.join(x for x in [r.route, stage] if x),
            closes_on=closes_on, later_step=_is_later_step(r.label, stage)))
    # A small extra (a family allowance) must not stand in for a main benefit of
    # the same kind whose amount the source only gives as "up to".
    main = [c for i, c in enumerate(components) if c.amount and not any(
        earlier.label == c.label and not earlier.amount for earlier in components[:i])]
    headline = next((Headline(component=c.label, amount=c.amount, currency=c.currency, basis=c.basis or '') for c in main), None)
    deadline_info = _derive_deadline(record, rounds)
    country, countries = _countries(record.destinations)
    return PublicOpportunity(id=record.id, title=record.scheme_name, provider=record.funder,
        country=country, countries=countries,
        levels=tuple(dict.fromkeys(LEVELS[p.degree_level.value] for p in record.programmes)),
        summary=record.summary, currency=headline.currency if headline else None, headline=headline, deadline=deadline_info, coverage=cov, funding_type=funding_type,
        components=tuple(components), eligibility=tuple(Eligibility(id=r.id, statement=r.requirement) for r in record.eligibility_rules),
        rounds=tuple(rounds), application=Application(note='Confirm the route and deadlines for your circumstances with the official provider.'),
        links=Links(summary=str(record.links.summary_url),requirements=str(record.links.requirements_url),portal=str(record.links.portal_url)),
        source_check=SourceCheck(checked_at=checked_at.isoformat(), result=source_state))
