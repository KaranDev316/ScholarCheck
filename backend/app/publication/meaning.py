"""What a checked record may be shown to say: cover, funding class, dates and status.

These rules only ever weaken a claim. A living allowance that the provider calls
a contribution is not living-cost cover; travel to a conference is not a flight
to the place of study; a diploma date is not an application deadline. They read
the record's own words, so the page a student sees and the publication decision
(``assurance.py``) cannot disagree about them.
"""

import re
from datetime import date, datetime

from app.publication.semantics import LATER_PAPERS, LATER_STAGE


def _re(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I)


# --- how far a benefit goes
CONTRIBUTION = _re(
    r'\bonly (?:a |as a )?contribut|\b(?:is|are|as|,) (?:only )?a contribution (?:to|toward)|\bcontribut\w+ (?:to|towards?) (?:the )?(?:\w+ )?(?:living|accommodation|rent|travel|tuition)'
    r'|\b(?:do|does|will|would)(?: not|n.t) (?:fully )?cover (?:the )?(?:full|all|entire|whole)|\bnot fully cover|\bown (?:financial )?(?:resources|funds|means)\b'
    r'|\bpartial(?:ly)? (?:cover|fund|contribut|waiv|exempt)')
# Costs a page says stay with the student. Without food and rent, a stipend is not living-cost cover.
STUDENT_PAYS = _re(r'\b(?:accommodation|housing|food|meals|rent|living (?:costs|expenses))\b[^.;]{0,120}\b(?:must|have to|should|need to) be (?:covered|paid|borne|met) by (?:the |each )?(?:student|scholar|recipient|applicant|you)'
                   r'|\b(?:student|scholar|recipient|you)s? (?:must|will have to|are responsible for|will be responsible for)[^.;]{0,60}\b(?:accommodation|food|living)\b')
# Cover that some holders get and others do not.
HEDGED = _re(r'\bgenerally\b|(?<!contribution )\bwhere (?:applicable|required|available|a universit)|\bmay (?:also )?(?:be |include|cover|receive)|\bin some cases\b')
CONDITIONAL = _re(
    r'\bwhere a universit|\bfull or partial\b|\bpartial or full\b|\bunder categor(?:y|ies)\b|\bcategory [a-d]\b|\bat public (?:universit|higher)'
    r'|\bfor (?:\w+ ){0,3}(?:external|internal|type [a-z]) (?:\w+ ){0,3}(?:recipients?|holders?)\b|\b(?:for the (?:full )?duration of|any|during) (?:the |a |an )?(?:\w+ )?residential\b'
    r'|\bprecise (?:benefits|terms)|\bdepend(?:s|ing)? on (?:the |your )?(?:scholarship |terms of (?:the |your ))?award\b|\bdepend(?:s|ing)? on (?:the )?(?:policy|host institution|university)')
TUITION_FREE = _re(r'\btuition[- ]free\b')
AT_PUBLIC = _re(r'\bat public (?:universit\w*|higher)')
LIVING = _re(r'\bliving (?:costs?|expenses)|\bcosts? of living')
# Words that say a cost is met only in part. Without them, "partial" only means that the extent was not confirmed.
DURATION = _re(r'\b(?:for )?(?:up to|(?:a )?max(?:imum|\.)?(?: period)?(?: of)?|at most) (?:\w+[- ]){1,3}(?:years?|months?|semesters?|trimesters?|terms?|research periods?|sessions?)\b')
LIMIT = _re(r'\bup to\b|\bmax(?:imum|\.)|\bcapped\b|\bat most\b|\d ?%|\bpart of\b|\bpartial|\bnot a full|\breduc(?:ed|tion)|\bremaining amount|\bone[- ]way\b|\bcontribut(?:e|es|ing|ion (?:to|towards?))\b')
AIR = _re(r'\bflights?\b|\bair ?fares?\b|\bair[- ]?(?:travel|ticket|line)|\bairline\b|\bplane ticket|\bpasaje|\bpassage[mn]|\bbillet|\btravel (?:costs|expenses) (?:to|from|between)|\breturn (?:travel|ticket|economy)|\bround[- ]trip')
OTHER_TRAVEL = _re(r'\bconference|\bresearch[- ]related travel|\bfield ?(?:work|trip)|\blocal transport|\bto classes\b|\bpublic transport|\bstudy (?:trip|visit)|\bacademic travel|\bcommut')
TOWARD_TRAVEL = _re(r'\btowards? (?:[\w ,()]+ )?travel\b')
ONE_WAY = _re(r'\bone[- ]way\b|\bsingle (?:ticket|journey|fare)\b|\bsolo ida\b')
# "The source does not state what it covers" says that nothing is known, not that something is paid.
NOTHING_KNOWN = _re(r'\b(?:does|do|did) not (?:state|say|specify|itemi[sz]e|describe|give|list|mention)\b|\bnot (?:itemi[sz]ed|specified|stated|described)\b|\bwithout (?:stating|saying)\b')
# What a benefit called "other" must name before it tells a student anything.
NAMES_MONEY = _re(r'\d{3}|\ballowance|\bstipend|\btuition|\breimburs|\bfees?\b|\bcosts?\b|\bexpenses|\binsurance|\bvisa\b|\bcourse|\baccommodation|\bhousing|\bmonthly|\bper (?:year|month)|\btravel|\bbooks|\blaptop|\bmembership|\btraining|\bgrant (?:of|worth)|%|\bincome (?:of|from) (?:the |a |an )?(?:\w+ )?(?:fund|endowment|bequest|gift)\b')


def benefit_text(component) -> str:
    return ' '.join([component.description or '', *component.conditions])


def says_something(component) -> str:
    """The description without the clauses that only say what the page leaves out."""

    return ' '.join(x for x in re.split(r'(?<=[.;])\s', component.description or '') if not NOTHING_KNOWN.search(x))


def is_concrete(component) -> bool:
    """Whether a student learns something about the money: a figure, or a named cost."""

    if component.kind.value == 'upfront_cost':
        return False
    if component.amount is not None:
        return True
    # "...; the source does not state what it covers" says nothing, the clause before it may.
    text = says_something(component)
    return bool(text) and (component.kind.value != 'other' or bool(NAMES_MONEY.search(text)))


def cover(components, kind: str, covered: set[str], record_text: str) -> tuple[str, str | None, bool, bool]:
    """``(state, detail, varies, limited)`` for tuition, living_support or travel.

    ``covered`` holds the ids whose checked coverage fact says this cost is covered.
    ``partial`` means named, but not confirmed in full; ``limited`` that the pages
    themselves say that the cost is met only in part.
    """

    own = [c for c in components if c.kind.value == kind and (c.description or c.amount is not None)]
    if kind == 'travel':
        own = [c for c in own if AIR.search(c.description or '') or not OTHER_TRAVEL.search(c.description or '')]
        # "Toward tuition, living expenses and travel" does not say that the way to the university is paid.
        own = [c for c in own if AIR.search(c.description or '') or not TOWARD_TRAVEL.search(c.description or '')]
    short = kind == 'living_support' and bool(STUDENT_PAYS.search(record_text) or any(
        CONTRIBUTION.search(x) and LIVING.search(x) for x in re.split(r'(?<=[.;])\s', record_text)))
    # "Fees are covered; the amount is not stated" still names a benefit.
    named = [c for c in own if says_something(c)]
    if any(c.id in covered and c.status.value == 'specified' and not short and not is_conditional(c) and not CONTRIBUTION.search(benefit_text(c))
           and not (kind == 'travel' and ONE_WAY.search(c.description or '')) for c in named):
        return 'stated', None, False, False
    if not named:
        return 'unspecified', None, False, False
    return 'partial', named[0].description, any(is_conditional(c) for c in named), short or any(is_limited(c) for c in named)


def is_conditional(component) -> bool:
    # "Extensions may be offered" in a condition says nothing about the benefit itself.
    # An award that is only for public universities, where study is free, depends on nothing.
    text = benefit_text(component)
    if TUITION_FREE.search(text):
        text = AT_PUBLIC.sub('', text)
    return bool(HEDGED.search(component.description or '') or CONDITIONAL.search(text))


def is_limited(component) -> bool:
    """The pages set a limit on what is paid. "For up to four years" limits the time, not the cover."""

    text = DURATION.sub('', component.description or '')
    return bool(LIMIT.search(text) or CONTRIBUTION.search(benefit_text(component)))


def funding_class(states: dict[str, str], varies: bool, limited: bool) -> str | None:
    """The one label a card shows. None means the pages do not settle it.

    A provider's own words "fully funded" are never used: only the three checked
    covers count. ``limited`` says that the pages set a limit on a main benefit.
    """

    tuition, living, flights = states['tuition'], states['living_costs'], states['flights']
    if varies:
        return 'Variable funding'
    if tuition == living == flights == 'stated':
        return 'Fully funded'
    if tuition == living == 'stated':
        return 'Tuition + stipend'
    if tuition == 'stated':
        return 'Partial funding' if limited else 'Tuition' if living == flights == 'unspecified' else None
    if living == 'stated':
        return 'Partial funding' if limited else 'Stipend' if tuition == flights == 'unspecified' else None
    return 'Partial funding' if limited else None


# --- dates
NOT_AN_APPLICATION = _re(r'\bdiplomas?\b|\bgraduat(?:e|ed|ion) (?:by|before|no later|date|ceremony)|\bdegree (?:must|certificate|obtained|awarded)|\bobtain(?:ed)? (?:the|a|their) (?:degree|diploma)'
                         r'|\bexchange rate\b|\bborn (?:on|after|before)|\bage\b')
APPLICATION_WORDS = _re(r'\bappl(?:y|ies|ication)|\bdeadline|\bclos(?:e|es|ing)|\bsubmi(?:t|ssion)|\bregist|\binscri|\bpostula|\bcandidatur|\bplazo|\bprazo|\brok\b|\bdue\b|\bbewerb')
# Steps after applying: checking an answer, results, accepting a place, a waiting list.
AFTER_APPLYING = _re(r'\bstatus check|\bchecking period|\bcheck(?:ing)? (?:the |your |their )?(?:application )?(?:status|results?)|\bresults?\b|\boffers? (?:are|is|will)|\baccept(?:ance|ing)? (?:of )?(?:the |an |your )?(?:offer|place|award)'
                     r'|\bappeals?\b|\bwaiting list|\blista de espera|\bconfirm(?:e|em|ar|ation|ing)? (?:\w+ ){0,2}(?:interest|interesse|place|vaga)|\bselecionad|\bsegunda chamada|\bterceira chamada'
                     r'|\bnominations?\b|\bsupporting documents\b|\bproof of|\bprogress report|\benrol+ment\b')
CLOSED_LABEL = _re(r'\(closed\)\s*$')


# Money for people who already hold the award, or a paper to hand in later.
OTHER_ROUND = _re(r'\bextension support\b|\brenewals?\b|\bcontinuing (?:students|scholars|recipients)|\bprogress report|\bdiploma (?:deadline|date|by)|\bgraduation (?:deadline|date)')


def is_later_step(label: str, stage: str | None, excerpt: str = '') -> bool:
    """A date that is not "apply by": it stays in the list of rounds, never in the headline."""

    if stage == 'nomination' or any(p.search(label) for p in (AFTER_APPLYING, LATER_STAGE, LATER_PAPERS, OTHER_ROUND)):
        return True
    return is_other_date(excerpt)


def is_other_date(excerpt: str) -> bool:
    """The quoted line is about a diploma, a birthday or an exchange rate, not about applying."""

    return bool(excerpt and NOT_AN_APPLICATION.search(excerpt) and not APPLICATION_WORDS.search(excerpt))


MONTHS = 'january february march april may june july august september october november december'.split()
_MONTH = r'(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)'
DAY = re.compile(rf'\b(?:(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({_MONTH})\b\.?(?:,? (\d{{4}}))?|({_MONTH})\b\.? (\d{{1,2}})(?:st|nd|rd|th)?\b(?:,? (\d{{4}}))?)', re.I)


def dates_in(text: str, year: int | None = None) -> list[date]:
    """Every day a text prints, in order; a day without a year takes ``year`` or is skipped."""

    found = []
    for d1, m1, y1, m2, d2, y2 in DAY.findall(text or ''):
        stated = y1 or y2
        if not stated and year is None:
            continue
        month = next(i for i, name in enumerate(MONTHS, 1) if name.startswith((m1 or m2).casefold()[:3]))
        try:
            found.append(date(int(stated or year), month, int(d1 or d2)))
        except ValueError:
            continue
    return found


OPENS = _re(r'\bopen(?:s|ed|ing)?\b')


def opening_day(excerpt: str, closes: date) -> date | None:
    """The day applications open, when the quoted lines print it beside the closing day."""

    days = [d if d <= closes else date(closes.year - 1, d.month, d.day) for d in dates_in(excerpt, closes.year) if d != closes]
    before = [d for d in days if d < closes and (closes - d).days < 330]
    ranged = re.search(rf'\bfrom\b|\d\s*(?:to|until|[-–—])\s*(?:\d|{_MONTH})|{_MONTH}\s*\d{{1,2}}(?:,? \d{{4}})?\s*(?:to|until|[-–—])', excerpt, re.I)
    return max(before) if before and (OPENS.search(excerpt) or ranged) else None


# --- status words
SAYS_OPEN = _re(r'\b(?:is|are) (?:now |currently )?open\b|\bnow open\b|\bcurrently open\b|\baccepting applications\b')
SAYS_CLOSED = _re(r'\b(?:applications?|call|competition|admission|round|programme|programmes|selection)\b[^.;\n]{0,90}\b(?:is|are|has|have|now) (?:\w+ ){0,2}closed\b|\bapplications closed\b'
                  r'|\bconcurso concluido\b|\bconvocatoria (?:cerrada|finalizada)|\bpostulaciones? (?:cerrad|finaliz)\w+|\binscri[çc](?:ões|ao|ão) encerrad|\bcandidatures? (?:closes|terminées)')
DISCONTINUED = _re(r'\b(?:scholarship|programme|program|scheme|award)\b[^.;\n]{0,60}\b(?:has been |is |was )?(?:discontinued|terminated permanently|no longer (?:offered|available|awarded))')
# "Deadline: Discontinued", or the word alone under such a heading, is said of the award itself.
DISCONTINUED_LINE = _re(r'^\W*(?:(?:deadline|status|application status)\W+)?discontinued\W*$')
NOT_OPEN = _re(r'\bnot (?:currently |presently )?open (?:for|to) (?:new )?applications?\b')


# --- wording for students
_THOUSANDS = re.compile(r'(?P<before>[€$£]\s?|\b(?:EUR|USD|GBP|HUF|RSD|CLP|BRL|UYU|IDR|VND|COP)\s)(?P<n>\d{1,3}(?:\.\d{3})+)(?:,(?P<cents>\d{2}))?(?![\d,.]*\d)')
_THOUSANDS_AFTER = re.compile(r'\b(?P<n>\d{1,3}(?:\.\d{3})+)(?:,(?P<cents>\d{2}))?(?=\s(?:€|EUR|euros?|pesos|dinara?|soles|reais|forint|HUF|RSD|UYU|CLP))')
_NOTES = (
    (_re(r"[,;]? (?:the |but the )?(?:provided |given |cited )?source lines do not (?:list|name|give|state) (?:those|these|the) (?:countries|regions)[^.;]*"), '; the official page links to the list'),
    (_re(r',? ?(?:which (?:are|is) )?outside (?:the (?:study )?levels?|the [\w\' ]+ levels?|this (?:record|award)|the scope)(?: (?:covered|recorded))?(?: here)?(?=[,.;]|$)'), ''),
    (_re(r'\bthe (?:provided |given |cited )?source(?: lines| text)?\b(?= (?:does|do|states?|says?|names?|notes?|also|describes?|gives?|lists?|provides?))'), 'the official page'),
)


def plain(text: str | None) -> str | None:
    """Public wording: thousands with commas, and none of the pipeline's own vocabulary."""

    if not text:
        return text
    def commas(m):
        whole = m['n'].replace('.', ',') + (f".{m['cents']}" if m['cents'] and m['cents'] != '00' else '')
        return (m.groupdict().get('before') or '') + whole
    text = _THOUSANDS_AFTER.sub(commas, _THOUSANDS.sub(commas, text))
    for pattern, words in _NOTES:
        text = pattern.sub(lambda m: words[:1].upper() + words[1:] if m.group()[:1].isupper() else words, text)
    return text


def today() -> date:
    return datetime.now().astimezone().date()


__all__ = ['CLOSED_LABEL', 'CONDITIONAL', 'CONTRIBUTION', 'HEDGED', 'DISCONTINUED', 'DISCONTINUED_LINE', 'NOT_OPEN', 'NOTHING_KNOWN', 'SAYS_CLOSED', 'SAYS_OPEN', 'cover', 'dates_in',
           'funding_class', 'is_concrete', 'is_limited', 'is_later_step', 'is_other_date', 'opening_day', 'plain', 'today']
