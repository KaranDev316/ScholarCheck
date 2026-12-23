"""The second, independent reading that decides whether the system may publish.

The gate (``gates.py``) proves that each value stands on an official page. That is
not enough to publish without a person: a diploma date also stands on the page, and
so does an allowance the page calls a contribution. This module reads the retained
pages again, without the extractor's quotes or the checker's verdicts, and asks what
a careful reader would ask: is the round closed, is the level really named, are the
benefits said at all, did the record leave out a date or a duty, is this a degree
award? It uses no model, so the same input always gives the same findings.

Each finding names the field and says what to do with it:

``correct``  the page has the answer; the extractor is sent back to that field only.
``source``   the pages held do not have the answer; other official pages may.
``refuse``   the award is outside the catalogue; no correction can change that.

Nothing here approves a claim. ``ASSURANCE_VERSION`` names the rules, and the queue
publishes only with a version that has passed the reliability evaluation.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Literal

from app.domain.models import VARIES, Opportunity
from app.models.public import public_record
from app.publication import meaning
from app.publication.contracts import SourceSnapshot, ValidationReport
from app.publication.facts import FactState
from app.publication.policy import CONFIRMED_HOSTS, is_approved_source

ASSURANCE_VERSION = 'assurance.5'


# Findings that another official page may answer.
SOURCE_CODES = frozenset({'no_level', 'no_benefit', 'no_eligibility', 'old_cycle', 'provider_not_named', 'level_open', 'studied_elsewhere'})


@dataclass(frozen=True)
class Finding:
    code: str
    field: str
    problem: str
    action: Literal['correct', 'source', 'refuse'] = 'correct'

    def __str__(self) -> str:
        return f'[{self.code}] {self.field}: {self.problem}'


def _re(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I)


LEVEL_NAMES = {
    'bachelor': _re(r"\bbachelor|\bbacca?laur[ée]at|\bundergraduate|\bfirst[- ](?:cycle|degree)|\blicen[cs]|\bgradua[çc][ãa]o|\bpregrado|\bBSc?\b|\bB[A-Z][A-Za-z]*\s?\(Hons\)|\blicenciatura|\bcarreras? universitaria|\bgrado\b|\bfirst cycle|\b(?:higher|tertiary) (?:education )?degree"),
    'taught_master': _re(r"\bmaster|\bm[áa]ster|\bmaestr[íi]a|\bmestrado|\bma[îi]trise|\bsecond[- ]cycle|\bMSc?\b|\bgraduate (?:degree|program|stud)|\bpostgraduate (?:taught|degree|stud|level|program)|\bmag[ií]ster|\bpostgraduate coursework"),
    'research_master': _re(r"\bmaster|\bm[áa]ster|\bmaestr[íi]a|\bmestrado|\bma[îi]trise|\bsecond[- ]cycle|\bmag[ií]ster|\bMPhil|\bgraduate (?:degree|program|stud)|\bhigher degrees? by research|\bHDR\b|\bpostgraduate research"),
    'doctoral': _re(r"\bph\.?\s?d|\bdoctora|\bdoctorat|\bdoutorado|\bD\.?Phil|\bpromotion\b|\bthird[- ]cycle|\bhigher degrees? by research|\bHDR\b|\bdoctor(?:'s)? degree"),
}
INTERNAL = _re(r'\bsource (?:lines?|text)\b|\bsnapshots?\b|\bextractor\b|\bchecker\b|\bquoted (?:line|passage)s?\b|\bthis record\b|\bprovided (?:lines|text|pages?)\b')
RETURN_DUTY = _re(r'\b(?:must|required|requires?|obliged|obligation|commit(?:ment|ted)?|undertake|expected|agree|bound) (?:\w+ ){0,6}return(?:ing)? (?:to|home)\b(?! the (?:form|application|document))|\bobligaci[óo]n de retorn')
SAYS_RETURN = _re(r'\breturn|\bretorn|\bgo(?:ing)? back')
SERVICE_DUTY = _re(r'\bservice (?:commitment|obligation|requirement)|\bscholarship[- ]for[- ]service\b|\b(?:must|required to|obliged to|commit to) (?:serve|work) (?:\w+ ){0,4}(?:for|at least) (?:\w+ ){0,3}(?:years?|months?)\b|\bbond(?:ed)? (?:of|for|period)\b')
SAYS_SERVICE = _re(r'\bservice (?:commitment|obligation|requirement|agreement|period)|\b(?:must|required|oblig\w+|commit\w*|undertake|agree) (?:to )?(?:\w+ ){0,2}(?:serve|work)\b|\bbond')
SHORT_STAY = _re(r'\b(\d{1,2}) ?(?:to|-|–|—) ?(\d{1,2}) months?\b|\b(?:up to|maximum(?: of)?|max\.?) (\d{1,2}) months?\b')
DEGREE_WORDS = _re(r'\bfull(?:[- ]time)? degree|\bdegree[- ](?:seeking|program|stud|course)|\b(?:complete|obtain|pursue|earn|towards?|leading to|enrol\w* in) (?:\w+ ){0,5}(?:degree|master|ph\.?d|doctorate|bachelor)|\bmaster(?:.s)? (?:degree|program)|\b(?:bachelor|doctoral|ph\.?d) (?:degree|program|stud)')
APPLICATION_CLOSES = _re(r'\b(?:application|submission|closing)s? (?:\w+ ){0,3}(?:deadline|clos|due|date|end)|\bdeadline (?:for|to|of) (?:\w+ ){0,3}(?:appl|submi)|\bapply by\b|\bappl(?:y|ications?) (?:\w+ ){0,6}(?:until|before|no later than|by)\b|\bappl(?:y|ications?)[^.;|\n]{0,60}\bbetween\b')
NOT_STUDENT = _re(r'\bnominat|\boutcomes?\b|\brefere(?:e|nce)|\bresults?\b|\bnotif|\binterview|\bannounce|\bcontinuing|\brenew|\bposted\b|\bpublished on\b|\bupdated\b|\bembass')
SINCE = _re(r'\bsince\b|\bonwards?\b|\bdepuis\b|\bcompter de\b|\bpartir d|\bdesde\b')
FIGURE = re.compile(r'(?<![\w.,])\d[\d.,\u00a0\u202f ]*\d|\d')


def _digits(text: str) -> set[str]:
    # "September 1, 2026" holds two figures: no thousands separator is followed by a space.
    return {re.sub(r'\D', '', m).lstrip('0') for m in FIGURE.findall(text.replace(', ', ' ; '))}


def _public_text(shown) -> Iterable[tuple[str, str]]:
    yield 'summary', shown.summary
    for c in shown.components:
        yield f'component:{c.id}', ' '.join([c.note or '', *c.conditions])
    for e in shown.eligibility:
        yield f'rule:{e.id}', e.statement
    for r in shown.rounds:
        yield f'round:{r.id}', f'{r.round} {r.note or ""}'


def findings(record: Opportunity, report: ValidationReport, snapshots: Mapping[str, SourceSnapshot], today: date | None = None,
             listed: bool = False) -> tuple[Finding, ...]:
    """Everything that stops this record from being published without a person.

    ``listed`` means that the provider's own list of awards led to this page, and that the
    blind reader will be asked who gives the award.
    """

    now = today or meaning.today()
    used = {r.snapshot_id for f in report.facts.facts for r in f.readings}
    pages = {k: s.body for k, s in snapshots.items() if k in used} or {k: s.body for k, s in snapshots.items()}
    text = '\n'.join(pages.values())
    lines = [line for line in text.splitlines() if line.strip()]
    shown = public_record(record, report, report.checked_at)
    found: list[Finding] = []
    found += _outside(record) + _not_one_award(record, lines) + _elsewhere(record, lines)
    if not listed and not is_approved_source(record.links.requirements_url, CONFIRMED_HOSTS) and not _names_provider(record, text):
        found.append(Finding('provider_not_named', 'funder', f'The pages held never name {record.funder}, so they do not show that this is its award.', 'source'))
    found += _levels(record, report, pages)
    found += _essentials(record, shown)
    found += _rounds(record, report, shown, lines, now)
    found += _duties(record, lines)
    found += _wording(shown, text)
    return tuple(found)


def _names_provider(record, text) -> bool:
    """A page that never names the funder may be somebody else's summary of the award."""

    words = {w for w in re.findall(r'[^\W\d_]{4,}', record.funder.casefold())} - {'government', 'ministry', 'university', 'foundation', 'council', 'national', 'institute', 'republic', 'department'}
    page = f'{text} {" ".join(str(x) for x in record.links.model_dump().values())}'.casefold()
    return not words or any(w in page for w in words) or any(len(a) > 2 and a.casefold() in page for a in re.findall(r'\b[A-Z]{3,}\b', record.funder))


def _outside(record):
    said = ' '.join([record.summary, *(meaning.benefit_text(c) for c in record.funding_components), *(p.name for p in record.programmes)])
    stays = [int(b or c) for a, b, c in SHORT_STAY.findall(said)]
    if stays and max(stays) <= 10 and re.search(r'\bresearch|\bstay|\bexchange|\bvisit', said, re.I) and not DEGREE_WORDS.search(said):
        return [Finding('not_a_degree', 'record', f'The award pays for a stay of at most {max(stays)} months and the page names no degree programme.', 'refuse')]
    return []


# "In addition to any other requirements stated for the specific award": the page is about a group of awards.
MANY_AWARDS = _re(r'\b(?:stated|listed|specified|required|set) (?:for|by|in) (?:the|each|every) (?:specific|individual|particular|respective) award\b|\ba category of (?:\w+[- ]){0,3}awards\b|\bShowing \d+\W\d+ of \d+ awards\b')
# A budget that faculties divide by their own criteria is no award that a student can judge.
BUDGET = _re(r'\ballocat\w*\b[^.;]{0,60}\b(?:to|among|amongst) (?:[\w-]+ ){0,3}(?:faculties|departments|divisions|graduate (?:units?|program\w*))\b')
GRADUATED = _re(r'\b(?:have|has|having) (?:met|completed|fulfilled|satisfied) (?:all )?(?:the |their )?requirements (?:to graduate|for graduation)\b')
ABROAD = _re(r'\b(?:institutions?|universit(?:y|ies)|stud(?:y|ying) (?:at|in))\b[^.;\n]{0,60}\b(?:or|and) (?:world-?\s?wide|abroad|overseas|elsewhere in the world)\b(?! (?:students?|applicants?|candidates?|fees?|qualifications?))')


def _not_one_award(record, lines):
    vague = all(c.amount is None and c.status.value == 'unspecified' for c in record.funding_components)
    if line := next((x for x in lines if MANY_AWARDS.search(x) or vague and BUDGET.search(x)), None):
        return [Finding('not_one_award', 'record', f'The page is about a group of awards, not one: "{line.strip()[:200]}".', 'refuse')]
    if any(GRADUATED.search(r.requirement) for r in record.eligibility_rules) and any(GRADUATED.search(x) for x in lines):
        return [Finding('not_a_degree', 'record', 'The award is for people who have finished the degree, not for studying.', 'refuse')]
    return []


def _elsewhere(record, lines):
    line = next((x for x in lines if ABROAD.search(x)), None)
    if line and VARIES not in record.destinations and len(record.destinations) == 1:
        return [Finding('studied_elsewhere', 'destinations', f'The award can be used outside the one country shown: "{line.strip()[:200]}".', 'source')]
    return []


POSTGRADUATE = _re(r'\bpostgraduate\b')
NAMES_MASTER = _re(r'\bmaster|\bM(?:Sc|A|Phil|Res|Eng|Ed|BA|Com|Mus|Nurs|LitRes|FA|Arch)\b|\bsecond[- ]cycle|\bpostgraduate (?:taught|coursework)|\bLLM\b')


def _levels(record, report, pages):
    out = []
    # "Postgraduate" can be an honours year, a master's or a PhD. The linked rules usually say which.
    text = '\n'.join(pages.values())
    if any('master' in p.degree_level.value for p in record.programmes) and POSTGRADUATE.search(text) and not NAMES_MASTER.search(text):
        out.append(Finding('level_open', 'programmes', 'The page says "postgraduate" and does not say which degrees.', 'source'))
    for p in record.programmes:
        level, names = p.degree_level.value, None
        names = LEVEL_NAMES.get(level)
        if names is None:
            continue
        fact = report.facts.find(f'programme:{p.id}.programme')
        cited = {r.snapshot_id for r in fact.readings} if fact else set()
        if not any(names.search(body) for k, body in pages.items() if k in cited or not cited):
            out.append(Finding('level_not_named', f'programme:{p.id}', f'The page never names the level "{level}". Do not work it out from a wider word such as '
                               '"postgraduate" or "higher education". Quote the line that names the level, or leave this programme out.', 'correct'))
    return out


def _essentials(record, shown):
    out = []
    if not record.programmes:
        out.append(Finding('no_level', 'programmes', 'No study level is confirmed.', 'source'))
    if not any(meaning.is_concrete(c) for c in record.funding_components):
        out.append(Finding('no_benefit', 'funding', 'The pages held do not say what the award pays.', 'source'))
    if not record.eligibility_rules:
        out.append(Finding('no_eligibility', 'eligibility', 'The pages held do not say who can apply.', 'source'))
    return out


def _rounds(record, report, shown, lines, now):
    out = []
    own = [r for r in shown.rounds if not r.later_step]
    known_closed = any(r.status == 'Closed' for r in shown.rounds) or shown.application_status.state in ('closed', 'discontinued')
    passed = bool(own) and all(r.closes_on and date.fromisoformat(r.closes_on) < now for r in own)
    if (gone := next((line for line in lines if meaning.DISCONTINUED_LINE.search(line)), None)) and shown.application_status.state != 'discontinued':
        out.append(Finding('discontinued_not_shown', 'summary', f'The page says "{gone.strip()}" where it gives the deadline or status. A student must not wait for a next round: '
                           'begin the summary with "This award is discontinued." and quote that line.'))
    says_closed = lambda line: meaning.SAYS_CLOSED.search(line) or meaning.NOT_OPEN.search(line) and shown.application_status.state != 'upcoming'
    closed = next((line for line in lines if says_closed(line) and not re.search(r'\bif\b|\bonce\b|\bwhen\b|\bafter\b|\bunless\b|\buntil\b', line, re.I)), None)
    if closed and not known_closed and not passed:
        out.append(Finding('closed_not_shown', 'rounds', f'The page says that applications are closed: "{closed.strip()[:200]}". Record that round with "(closed)" at the end of '
                           'its label and quote this line, or, if the line is about another award or round, record the round that is open with its own line.'))
    for r in record.rounds:
        quote = '\n'.join(x.excerpt for x in fact.readings) if (fact := report.facts.find(f'round:{r.id}.deadline')) and fact.state is FactState.STATED else ''
        if meaning.is_other_date(quote):
            out.append(Finding('not_an_application_date', f'round:{r.id}', 'This date is about a diploma, an age or an exchange rate, not about applying. Remove the round, or move the date to the requirement it belongs to.'))
    held = ' '.join(f'{r.date_as_published} {r.note or ""} {r.round}' for r in shown.rounds) + ' ' + ' '.join(e.statement for e in shown.eligibility)
    known = {(d.month, d.day) for d in meaning.dates_in(held, now.year)}
    for line in lines:
        if not APPLICATION_CLOSES.search(line) or NOT_STUDENT.search(line) or len(line) > 600:
            continue
        missed = [d for d in meaning.dates_in(line) if d >= now and (d.month, d.day) not in known]
        if missed and not any((d.month, d.day) in known for d in meaning.dates_in(line)):
            out.append(Finding('missed_deadline', 'rounds', f'The page prints an application date that the record leaves out: "{line.strip()[:240]}". Add it as a round if it is a date for students applying to this award.'))
            break
    # The academic year 2025-2026 started in 2025; "since autumn 2024" is a rule still in force.
    years = [int(y) for r in record.rounds for y in re.findall(r'(?<!\d{4}[-–/])\b(20\d\d)\b', f'{r.label} {r.intake or ""}') if not SINCE.search(f'{r.label} {r.intake or ""}')]
    years += [int(r.closes_on[:4]) for r in shown.rounds if r.closes_on]
    if years and max(years) < now.year:
        out.append(Finding('old_cycle', 'rounds', f'The newest round on the page is from {max(years)}.', 'source'))
    return out


def _duties(record, lines):
    # A return ticket among the benefits is not the duty to go home.
    said = ' '.join([record.summary, *(r.requirement for r in record.eligibility_rules), *(x for c in record.funding_components for x in c.conditions if not re.search(r'travel|flight|air|ticket', x, re.I))])
    out = []
    for code, duty, says, what in (('return_duty', RETURN_DUTY, SAYS_RETURN, 'return to their home country'), ('service_duty', SERVICE_DUTY, SAYS_SERVICE, 'work or serve after the award')):
        # The name of an award ("Scholarship-for-Service") tells a student nothing about the duty.
        line = next(iter(sorted((x for x in lines if duty.search(x)), key=lambda x: bool(re.search(r'scholarship[- ]for[- ]service', x, re.I)))), None)
        if line and not says.search(said):
            out.append(Finding(code, 'eligibility', f'The page says that holders must {what}: "{line.strip()[:240]}". Add this as a requirement with that line as its quote.'))
    return out


def _wording(shown, text):
    out, printed = [], _digits(text)
    joined = re.sub(r'\D', '', text)
    for field, words in _public_text(shown):
        if m := INTERNAL.search(words):
            out.append(Finding('internal_wording', field, f'"{m.group()}" is a note about how the record was made. Write only what the provider says to students.'))
        loose = sorted(n for n in _digits(words) if len(n) >= 3 and n not in printed and n.removesuffix('00') not in printed and n not in joined)
        if loose:
            out.append(Finding('figure_not_printed', field, f'The figure {", ".join(loose)} does not stand on the official page. Use only figures that the page prints.'))
    return out


def disagreements(record: Opportunity, report: ValidationReport, others: Iterable[tuple[str, ValidationReport]]) -> tuple[Finding, ...]:
    """Two records that quote one passage must not say different things about what it covers."""

    def covers(r):
        return {(x.snapshot_id.rsplit('-', 1)[0], ' '.join(x.excerpt.split()).casefold()): f.state.value if f.state is not FactState.STATED else x.value
                for f in r.facts.facts if f.kind.value == 'coverage' for x in f.readings}
    mine, out = covers(report), []
    for name, other in others:
        if name == record.id:
            continue
        for key, value in covers(other).items():
            if key in mine and mine[key] != value:
                out.append(Finding('records_disagree', 'funding', f'The record {name} reads the same passage as "{value}", this one as "{mine[key]}": "{key[1][:160]}".'))
    return tuple(out)


def code_of(reason: str) -> str | None:
    """The finding code a stored reason starts with."""

    m = re.match(r'\[([a-z_]+)\] ', reason)
    return m[1] if m else None


__all__ = ['ASSURANCE_VERSION', 'Finding', 'SOURCE_CODES', 'code_of', 'disagreements', 'findings']
