"""Explicit public allowlist. No evidence, snapshots or revision metadata."""
from datetime import date, datetime, timezone
import re
from typing import Literal
from pydantic import Field
from app.domain.models import VARIES, DomainModel, OfficialLinks as InternalLinks
from app.publication.facts import MaterialFacts, FactState
from app.publication import meaning
from app.publication.meaning import plain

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

class ApplicationStatus(DomainModel):
    # Whether a student can apply now; never a statement about the programme itself.
    state: Literal['open', 'closed', 'upcoming', 'next_round_not_announced', 'unconfirmed', 'discontinued'] = 'unconfirmed'
    note: str
    opens_on: str | None = None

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
    application_status: ApplicationStatus | None = None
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


FULL_DATE = re.compile(r'\b(?:(\d{1,2})(?:st|nd|rd|th)?(?: of)? ([A-Za-z]{3,9})\.?,? (\d{4})|([A-Za-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4}))\b')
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


CLOSED = meaning.CLOSED_LABEL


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


def _stage(shown: PublicRound) -> str:
    return (shown.note or '').rpartition('; ')[2]


YEAR = r'\b20\d\d\b'


def _month_passed(shown: PublicRound, today: date) -> bool:
    """Whether "mid-March" of a round labelled 2026 is over: a day cannot be later than its round's year."""

    years = re.findall(YEAR, shown.round)
    months = [i for i, m in enumerate(meaning.MONTHS, 1) if re.search(rf'\b{m}\b', shown.date_as_published, re.I)]
    return bool(years and months) and (int(max(years)), max(months)) < (today.year, today.month)


NEXT_ROUND = re.compile(r'\bnext (?:call|round|competition|intake|cycle|application period)\b', re.I)


def _status(record, rounds: list[PublicRound], excerpts: dict[str, str], dates_doubtful: bool) -> ApplicationStatus:
    """Open, closed or not known, from what the pages print and today's date."""

    own = [r for r in rounds if not r.later_step]
    today = meaning.today()
    if meaning.DISCONTINUED.search(record.summary):
        return ApplicationStatus(state='discontinued', note='The official page says that this award is no longer offered.')
    if dates_doubtful:
        return ApplicationStatus(state='unconfirmed', note='The official page changed since our last full check. Confirm the dates there.')
    live = [r for r in own if r.status != 'Closed' and not (meaning.SAYS_CLOSED.search(excerpts.get(r.id, '')) and len(own) == 1)]
    ahead = sorted(((date.fromisoformat(r.closes_on), r) for r in live if r.closes_on and date.fromisoformat(r.closes_on) >= today), key=lambda x: x[0])
    upcoming = None
    for closes, r in ahead:
        opens = meaning.opening_day(excerpts.get(r.id, ''), closes)
        if opens and opens > today:
            upcoming = upcoming or ApplicationStatus(state='upcoming', opens_on=opens.isoformat(), note=f'Applications open on {opens:%-d %B %Y} and close on {closes:%-d %B %Y}.')
        elif opens or meaning.SAYS_OPEN.search(f"{r.round} {excerpts.get(r.id, '')}"):
            return ApplicationStatus(state='open', note=f'Applications close on {closes:%-d %B %Y}.', opens_on=opens.isoformat() if opens else None)
    if upcoming:
        return upcoming
    if any(_stage(r) == 'scholarship' for _, r in ahead):
        ahead = [x for x in ahead if _stage(x[1]) == 'scholarship']
    if ahead:
        return ApplicationStatus(state='unconfirmed', note=f'Applications close on {ahead[0][0]:%-d %B %Y}. The page does not say when they open.')
    if own and not live:
        return ApplicationStatus(state='closed', note='The official page says that applications are closed. The next round is not confirmed.')
    # "Next call: August 2027" beside a round that has ended announces a round; it does not open one.
    announced = [r for r in live if not r.closes_on and NEXT_ROUND.search(r.round)]
    ended = [r for r in own if r not in announced]
    if announced and ended and all(r.status == 'Closed' or (r.closes_on and date.fromisoformat(r.closes_on) < today) for r in ended):
        return ApplicationStatus(state='closed', note=f'Applications are closed. The official page announces: {announced[0].round.rstrip(".")}.')
    undated = [r for r in live if not r.closes_on]
    # "Open since August" says little in December: such a page is not proof that a student can still apply.
    recent = lambda text: all((today - d).days < 90 for d in meaning.dates_in(text))
    if any(meaning.SAYS_OPEN.search(t) and recent(t) for t in (f"{r.round} {excerpts.get(r.id, '')}" for r in undated)):
        return ApplicationStatus(state='open', note='The official page says that applications are open. Confirm the closing date there.')
    if undated and all(_month_passed(r, today) for r in undated):
        return ApplicationStatus(state='next_round_not_announced', note=f'The last published date was {undated[0].date_as_published} ({re.search(YEAR, undated[0].round).group()} round). No later round is confirmed.')
    if live and not undated:
        last = max(r.closes_on for r in live)
        return ApplicationStatus(state='next_round_not_announced', note=f'The last published deadline was {date.fromisoformat(last):%-d %B %Y}. No later round is confirmed.')
    return ApplicationStatus(state='unconfirmed', note='The official page does not settle whether applications are open. Confirm with the provider.')


def _derive_deadline(record, rounds: list[PublicRound], dates_doubtful: bool = False) -> PublicDeadline:
    source_url = str(record.links.requirements_url)
    if dates_doubtful:
        # Keep what was last confirmed, but never as a date to rely on.
        known = [r.date_as_published for r in rounds if not r.later_step and r.closes_on]
        return PublicDeadline(type='unknown', source_url=source_url, note=(
            'The official page changed since our last full check. ' + (f'The last confirmed date was {known[0]}. ' if known else '') + 'Confirm it with the provider.'))
    if meaning.DISCONTINUED.search(record.summary):
        return PublicDeadline(type='varies', source_url=source_url, note='The official page says that this award is no longer offered.')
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
        # The day to apply for the award itself, when the page prints one; the earlier day for the course is said beside it.
        award = sorted(r.closes_on for r in own if r.closes_on in upcoming and _stage(r) == 'scholarship')
        course = [r for r in own if r.closes_on in upcoming and _stage(r) == 'admission']
        if award and course and min(r.closes_on for r in course) < award[0]:
            first = date.fromisoformat(min(r.closes_on for r in course))
            return PublicDeadline(type='fixed', date=award[0], source_url=source_url, note=(
                f'This is the day for the scholarship. The official page gives {first:%-d %B %Y} for the course application, which comes first.'))
        return PublicDeadline(type='fixed', date=chosen, source_url=source_url)

    entries = {r.id: r.intake or '' for r in record.rounds}
    started = [_started_entry(entries.get(r.id, '')) for r in own]
    if started and all(started):
        return PublicDeadline(type='varies', source_url=source_url, note=(
            f'The official page describes {started[0]} entry, which has already started. Ask the provider about the next round.'))

    combined = ' '.join(f'{r.round} {r.note}' for r in rounds).casefold()
    said = list(dict.fromkeys(r.date_as_published for r in own if r.date_as_published != 'Not stated'))
    # "Close on the 15th of October" is a day to know, also when the institution sends the application in.
    printed = any(re.search(rf'\b(?:{"|".join(meaning.MONTHS)})\b', x, re.I) and re.search(r'\d', x) for x in said)
    if 'institution' in combined or re.search(r'(?:^|; )(?:university|nomination)(?: |$)', combined):
        return PublicDeadline(
            type='varies',
            note=(f'The official page prints “{said[0]}”; your institution may set an earlier day. Ask its graduate office.' if printed
                  else "Set by your institution. Confirm with your university's graduate office."),
            source_url=source_url,
        )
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


def _current(rounds: list[PublicRound]) -> list[PublicRound]:
    """Without rounds more than a year older than the newest: pages keep them by mistake."""

    dated = [r.closes_on for r in rounds if r.closes_on]
    if len(rounds) < 2:
        return rounds
    newest = max([meaning.today().isoformat(), *dated])
    kept = [r for r in rounds if not r.closes_on or int(newest[:4]) - int(r.closes_on[:4]) <= 1]
    return kept or rounds


NOW_OPEN = re.compile(r'[,;]?\s*\(?\b(?:applications )?(?:are )?(?:now|currently) open\b\)?', re.I)
SURE = {'Fully funded', 'Tuition + stipend', 'Tuition', 'Stipend'}


def essentials(shown: PublicOpportunity) -> PublicOpportunity:
    """The record as students see it: only what is confirmed gets a label of ours.

    In three evaluations the benefit's own text was right where our label for it was wrong
    ("living support" for money without a stated purpose, "partly covered" for free tuition).
    So a cost is either confirmed as covered or left to the provider's words, which stay complete.
    """

    sure = lambda c: c if c.state == 'stated' else Coverage(state='unspecified')
    cover = FundingCoverage(tuition=sure(shown.coverage.tuition), living_costs=sure(shown.coverage.living_costs), flights=sure(shown.coverage.flights))
    kinds = {'Tuition': cover.tuition, 'Living Support': cover.living_costs, 'Travel': cover.flights}
    plain_label = lambda label: 'Award component' if label in kinds and kinds[label].state != 'stated' else label
    today = meaning.today().isoformat()
    return shown.model_copy(update={
        'coverage': cover, 'funding_type': shown.funding_type if shown.funding_type in SURE else None,
        'components': tuple(c.model_copy(update={'label': plain_label(c.label)}) for c in shown.components),
        'headline': shown.headline and shown.headline.model_copy(update={'component': plain_label(shown.headline.component)}),
        'rounds': tuple(r.model_copy(update={'round': NOW_OPEN.sub('', r.round).strip() or r.round}) if r.closes_on and r.closes_on < today else r for r in shown.rounds)})


def public_record(record, report, checked_at, source_state='matches', uncertain=None):
    """What a student may see. ``uncertain`` names the facts whose line left a changed page;
    None with a changed page means that nobody knows which, so every date is doubtful."""

    dates_doubtful = source_state == 'changed' and (uncertain is None or any(x.startswith('round:') for x in uncertain))
    uncertain = frozenset(uncertain or ()) if source_state == 'changed' else frozenset()
    facts = report.facts
    def value(key):
        fact = facts.find(key)
        return fact.value if fact and fact.state is FactState.STATED else None
    def excerpt(key):
        fact = facts.find(key)
        return '\n'.join(r.excerpt for r in fact.readings) if fact else ''
    # The whole record's words: a limit stated once ("only a contribution") applies to the benefit it names.
    words = ' '.join([record.summary, *(meaning.benefit_text(c) for c in record.funding_components)])
    coverage, varies, limited = {}, False, False
    for field, expected, kind in [('tuition', 'full tuition', 'tuition'), ('living_costs', 'living costs', 'living_support'), ('flights', 'flights', 'travel')]:
        covered = {c.id for c in record.funding_components if f'component:{c.id}' not in uncertain and value(f'component:{c.id}.coverage') == expected}
        state, detail, changes, short = meaning.cover(record.funding_components, kind, covered, words)
        coverage[field] = Coverage(state=state, detail=plain(detail))
        varies = varies or changes
        limited = limited or short
    limited = limited or any(meaning.is_limited(c) for c in record.funding_components if c.kind.value == 'other' and 'full' in (c.description or ''))
    cov = FundingCoverage(**coverage)
    funding_type = meaning.funding_class({k: v.state for k, v in coverage.items()}, varies, limited)
    components = []
    for c in record.funding_components:
        year = value(f'component:{c.id}.rate_year')
        components.append(Component(id=c.id, label='Award component' if c.kind.value == 'other' else c.kind.value.replace('_', ' ').title(),
            state='unspecified' if c.status.value == 'unspecified' else 'stated',
            amount=(f'{c.amount:,f}' if c.amount is not None else None),
            currency=c.currency,
            basis='; '.join(x for x in [c.period, f'{year} rate' if year else None] if x) or None,
            note=plain(c.description), conditions=tuple(plain(x) for x in c.conditions)))
    rounds = []
    for r in record.rounds:
        deadline = value(f'round:{r.id}.deadline')
        stage = value(f'round:{r.id}.stage')
        # No year -> no inference of an open round. Client only ages complete dates.
        closes_on = _parse_iso_deadline(deadline)
        rounds.append(PublicRound(id=r.id, round=r.label, date_as_published=deadline or 'Not stated',
            status='Closed' if CLOSED.search(r.label) else 'Deadline published' if closes_on else 'Confirm with provider',
            note='; '.join(x for x in [r.route, stage] if x),
            closes_on=closes_on, later_step=meaning.is_later_step(r.label, stage, excerpt(f'round:{r.id}.deadline'))))
    rounds = _current(rounds)
    # A small extra (a family allowance) must not stand in for a main benefit of
    # the same kind whose amount the source only gives as "up to".
    main = [c for i, c in enumerate(components) if c.amount and not any(
        earlier.label == c.label and not earlier.amount for earlier in components[:i])]
    headline = next((Headline(component=c.label, amount=c.amount, currency=c.currency, basis=c.basis or '') for c in main), None)
    deadline_info = _derive_deadline(record, rounds, dates_doubtful)
    status = _status(record, rounds, {r.id: excerpt(f'round:{r.id}.deadline') or excerpt(f'round:{r.id}.label') for r in record.rounds}, dates_doubtful)
    country, countries = _countries(record.destinations)
    return PublicOpportunity(id=record.id, title=record.scheme_name, provider=record.funder,
        country=country, countries=countries,
        levels=tuple(dict.fromkeys(LEVELS[p.degree_level.value] for p in record.programmes)),
        summary=plain(record.summary), currency=headline.currency if headline else None, headline=headline, deadline=deadline_info, application_status=status, coverage=cov, funding_type=funding_type,
        components=tuple(components), eligibility=tuple(Eligibility(id=r.id, statement=plain(r.requirement)) for r in record.eligibility_rules),
        rounds=tuple(rounds), application=Application(note='Confirm the route and deadlines for your circumstances with the official provider.'),
        links=Links(summary=str(record.links.summary_url),requirements=str(record.links.requirements_url),portal=str(record.links.portal_url)),
        source_check=SourceCheck(checked_at=checked_at.isoformat(), result=source_state))
