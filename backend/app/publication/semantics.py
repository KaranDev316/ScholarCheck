"""What a quoted sentence means for the claim it is quoted for.

The rest of the gate asks whether a value occurs in its quote. That let through
"otherwise the scholarship is considered a loan" as a loan, "$10,000 contribution
to the graduate unit" as a student benefit and "2028*", with "* Estimate" below
the table, as a confirmed date. These checks read the sentence that carries the
value and hold the claim when the sentence limits it in a way the record does
not say. They hold and never approve: silence here is not proof of accuracy.

Messages are written for the extractor as well as the operator, because a held
claim is sent back once with them.
"""

import re
from collections.abc import Iterable, Mapping

from app.domain.models import Opportunity
from app.publication.contracts import SourceSnapshot
from app.publication.facts import FactState, MaterialFact, MaterialFacts
from app.publication.values import amount_in_text


def _re(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I)


# --- funding
CONDITIONAL_LOAN = _re(r'\botherwise\b[^.;]{0,80}\bloan|\b(?:if|unless)\b[^.;]{0,160}\bloan\b|\bloan\b[^.;]{0,80}\b(?:if|unless)\b'
                       r'|\b(?:convert|becom|consider|treat|turn)\w*\b[^.;]{0,30}\bloan\b')
REPAYMENT = _re(r'\brepay\w*[^.;]{0,60}\b(?:award|scholarship|stipend|fellowship|grant|required)\b|\b(?:award|scholarship|stipend|fellowship|grant)\b[^.;]{0,60}\b(?:repaid|be repayable|pay back)\b')
SAYS_REPAY = _re(r'\bloan|\brepa[iy]|\breimburs|\brefund|\bpay back|\breturn(?:ed)? (?:the|any|all)|rembours')
FORGIVABLE = _re(r'\bforgiv\w*')
_BODY = r'(?:units?|departments?|facult(?:y|ies)|supervisors?|schools?|institutions?|universit(?:y|ies)|colleges?|cent(?:re|er)s?|laborator(?:y|ies)|programs?|programmes?)'
TO_BODY = _re(rf'(?:\b(?:contributions?|payments?|funding|funds|support|allowances?|paid|made|provided|transferred|allocated)|[$€£]\s?[\d,.]+)(?: \w+){{0,4}}?(?<!addition) to (?:the |your |their |its |each |a )?(?:\w+ )?{_BODY}\b')
BODY_GETS = _re(rf'^(?:the |each |a |your )?(?:\w+ ){{0,2}}?{_BODY} (?:will |also |may ){{0,2}}(?:receives?|gets?|(?:is|are|be) (?:paid|given|awarded))\b')
_PERSON = r'(?:students?|recipients?|scholars?|holders?|awardees?|candidates?|fellows?|applicants?|you)'
TO_STUDENT = _re(rf'\bto (?:\w+ ){{0,5}}?{_PERSON}\b|^(?:\w+ ){{0,4}}?{_PERSON} (?:will |also |may ){{0,2}}(?:receive|get|are (?:paid|given|awarded))\b|on behalf of')
RESEARCH_MONEY = _re(r'\bresearch (?:\w+ )?(?:allowances?|grants?|funds?|contributions?|costs?|expenses)\b|\bproject costs?\b|\bconference|\bfieldwork\b')
LIVING_MONEY = _re(r'\bliving\b|\bstipend|\bmaintenance\b|\bsubsistence\b|\bmonthly\b|per month|\bsalary\b')
ONE_TIME = _re(r'\bone[- ](?:time|off)\b|\blump[- ]sum\b|\bsingle payment\b|\bnon-?recurring\b|\bpaid once\b')
GUARANTEE = _re(r'\bguarant\w*|\bgaranti\w*')
NO_GUARANTEE = _re(r"\b(?:not|no|cannot|never|n't|without)\b[^.;]{0,30}\bguarant\w*")
EXTRA_COST = _re(r'\b(?:costs?|fees?|premiums?)\b[^.;]{0,80}\b(?:in addition to|not (?:covered|included)|extra|must be paid|responsib)|\b(?:is|are) not (?:covered|included)\b|\bresponsible for (?:paying|the cost|their)')
# "Four scholarships are awarded annually" is how often awards are made, not a yearly payment.
AWARDED_EVERY = _re(r'\b(?:awards?|scholarships?|fellowships?|prizes?|bursar(?:y|ies))\b[^.;]{0,60}\b(?:awarded|offered|made|given|granted|available|presented)\b(?:(?![$€£]|\d)[^.;]){0,30}?\b(?P<often>annually|yearly|each year|every year|per year)\b')
RECENT_VALUE = _re(r'\b(?:recently|lately|in recent years|in the past|in previous years|has (?:recently )?been about)\b')
SAYS_RECENT = _re(r'\brecent|\blately\b|\bpast\b|\bprevious|\bsubject to change\b|\babout\b')
PER_TIME = _re(r'\b(?:per|a|each|every)\s+(?P<unit>month|year|annum|semester|term|session|week)\b|\b(?P<adverb>monthly|annually|yearly)\b|\bp\.?\s?a\b')
FIGURE = re.compile(r'(?P<currency>CAD|AUD|EUR|USD|€|£)?\s?\$?\s?(?P<number>\d[\d,]*(?:\.\d{2})?)(?=(?P<after>[^.;\d]{0,40}))')
MAXIMUM_AFTER = _re(r'^\s*(?:\(\s*)?(?:maximum|max\b|or less)')
SAYS_MAXIMUM = _re(r'\bup to\b|\bmax|\bor less\b|\bat most\b|\bjusqu')

# --- deadlines
LATER_STAGE = _re(r'\b(?:second|third|fourth|fifth|final|[2-9](?:nd|rd|th))[- ]stage\b|\bstage (?:[2-9]|two|three|four)\b|\bsecond step|\bshort-?listed|\bfinalists?\b|\binterviews?\b')
LATER_PAPERS = _re(r'\btranscripts?\b|\bsupporting documents?\b|\brefere(?:e|nce)s?\b|\bletters? of (?:reference|recommendation)\b|\brecommendation letters?\b')
APPLYING = _re(r'\bappl(?:y|ies|ications?)\b')
NOMINATING = _re(r'\bnominat(?:e|es|ing|ions?|ed by)\b')
BODY_SENDS = _re(rf'^(?P<who>(?:\w+[ ,]+){{0,3}}?{_BODY})\b[^.;]{{0,200}}?\b(?:submit|forward|send|rank|nominate)\b')
LABEL_NOMINATION = _re(r'\bnominat|\brank|\binternal\b|\bforward')
ESTIMATE = _re(r'\bestimat\w*|\btentative\w*|\banticipated\b|\bprovisional\w*|\bapprox\w*|\bindicative\b|\bto be confirmed\b|\btbc\b|\bsubject to change\b'
               r'|\b(?:is|are|be) expected to (?:be|open|close|fall)\b|\bexpected (?:deadline|date|closing)|\b(?:is|are|will) likely\b')
SAYS_ESTIMATE = _re(r'estimat|tentativ|expected|anticipat|provisional|approx|likely|indicative|unconfirmed|to be confirmed|subject to change|\baround\b|\babout\b')
FOOTNOTE = re.compile(r'(\*+|\^+|†+|‡+)')
ADMISSION = _re(r'\badmissions?\b|\badmitted\b')
AWARD = _re(r'\bscholarships?\b|\bawards?\b|\bfellowships?\b|\bfunding\b|\bbursar(?:y|ies)\b|\bstipends?\b|\bbourses?\b')
YEARS = re.compile(r'\b(20\d{2})(?:\s?[-–/]\s?(\d{2,4}))?\b')
CYCLE_HEADING = _re(r'\bappl|\bround|\bdates?\b|\bdeadline|\bintake|\bcycle|\bacademic year|\bcompetition|\bentry')

# "Application Dates: Winter" is when to apply, not when study starts.
WHEN_TO_APPLY = _re(r'^\W*application (?:dates?|period|season|window)s?\s*[:|]')

# --- levels
# A degree that an applicant already holds says nothing about the study that is paid.
HELD_BEFORE = _re(r'\balready (?:have|has|hold|holds|holding|completed|obtained|studied)\b|\bprevious(?:ly)?\b|\bprior\b|\b(?:hold|holds|holding|gained|obtained) (?:a|an|another)\b')
BOTH_MASTERS = _re(r"\bmaster\W?s?\b[^.;]{0,40}?\b(?:research(?:[- ](?:stream|based))?\W{0,3}(?:or|and|/)\W{0,3}(?:professional|course(?:work|[- ]based)|taught)"
                   r"|(?:professional|course(?:work|[- ]based)|taught)\W{0,3}(?:or|and|/)\W{0,3}research)"
                   r"|\b(?:(?:professional|course(?:work|[- ]based)|taught) (?:or|and) research|research (?:or|and) (?:professional|course(?:work|[- ]based)|taught))[- \w]{0,12} master")

# --- eligibility
PREFERENCE = _re(r'\bprefer\w*|\bpriority\b|\bdesirable\b|\bideally\b|\ban asset\b|\badvantage\w*|\bencouraged\b|\bfavou?r(?:ed|ably)\b')
MANDATORY = _re(r'\bmust\b|\brequire[ds]?\b|\brequirements?\b|\bneeds? to\b|\bhave to\b|\bonly\b|\bmandatory\b|\bcompulsory\b|\bnot eligible\b|\bineligible\b|\bdoi(?:t|vent)\b')
EXCEPTION = _re(r'\bexcept(?:ion|ions|ing)?\b|\bunless\b|\bwith the exception\b|\bdoes not apply to\b|\bexempt(?:ed)?\b')
SAYS_EXCEPTION = _re(r'\bexcept|\bunless\b|\bexempt|\bother than\b|\bexclud|\bdoes not apply\b|\bwithout\b|\bor\b|\bif\b|\bnot\b')
PERMISSION = _re(r'\bopen to\b|\b(?:is|are) eligible\b|\bmay\b|\bcan\b|\bregardless\b')
NATIONAL = _re(r'\bcitizen|\bnational|\bpassport|\bcountr(?:y|ies)\b|\binternation|\bdomestic\b|\bforeign|\bcitoyen|\bétrang|\bindigenous\b|\baborigin')
RESIDENT = _re(r'\bresid|\bdomestic\b|\bliv(?:e|ing) in\b|\bdomicil|\brésid|\bhome (?:country|region)\b')
CLAIMS_INTERNATIONAL = _re(r'\binternational (?:applicant|student|candidate|graduate)|\bforeign (?:applicant|student)|\boverseas (?:applicant|student)')
INTERNATIONAL = _re(r'\binternation|\bforeign|\boutside\b|\babroad\b|\boverseas\b|\bétrang|\bnon-?(?:citizen|resident)|\ball nationalit|\bany (?:country|nationality)|\ball countries|\bregardless of (?:citizenship|nationality)|\bvisa\b|\bstudy permit\b|\bworldwide\b|\baround the world\b|\bnot (?:a |an )?(?:citizen|permanent resident)')


def sentences(text: str) -> list[str]:
    return [part.strip() for line in text.splitlines() for part in re.split(r'(?<=[.!?])\s+(?=[A-Z“"(])', line) if part.strip()]


OTHER_FIGURE = re.compile(r'\b(?:plus|and)\b(?=\s+(?:an?\s+|the\s+)?(?:[A-Z]{3}\s?)?[$€£¥]?\s?\d)')


def paid_to_others(sentence: str, amount=None) -> bool:
    """The sentence sends this money to a department or institution, not to the student.

    "$37,000 stipend plus $16,000 paid to the institution" gives each figure its own
    destination: only the part with this amount counts or, without an amount, every part.
    """
    parts = OTHER_FIGURE.split(sentence)
    if amount is not None:
        parts = [p for p in parts if amount_in_text(amount, p)] or [sentence]
    return all((TO_BODY.search(p) or BODY_GETS.search(p)) and not TO_STUDENT.search(p) for p in parts)


def _quotes(*facts: MaterialFact | None) -> list[str]:
    return [reading.excerpt for fact in facts if fact is not None for reading in fact.readings]


def _words(text: str) -> set[str]:
    return {word[:6] for word in re.findall(r"[^\W\d_]{4,}", text.casefold())}


def _closest(claim: str, parts: list[str]) -> str:
    """The part that says what the claim says; all of them when none clearly does (a translation, say)."""

    wanted = _words(claim)
    score = lambda part: len(wanted & _words(part)) / max(1, len(wanted))
    best = max(parts, key=score, default='')
    return best if best and score(best) >= 0.4 else ' '.join(parts)


def _clauses(text: str) -> list[str]:
    return [part for part in re.split(r'[;,](?=\s)', text) if part.strip()]


def _any(pattern: re.Pattern, texts: Iterable[str]) -> bool:
    return any(pattern.search(text) for text in texts)


def semantic_problems(record: Opportunity, facts: MaterialFacts, snapshots: Mapping[str, SourceSnapshot]) -> list[str]:
    cited = {r.snapshot_id for f in facts.facts for r in f.readings}
    pages = [snapshots[name] for name in sorted(cited) if name in snapshots]
    found = [*_funding(record, facts, pages), *_deadlines(record, facts, snapshots), *_eligibility(record, facts), *_levels(record, facts)]
    return list(dict.fromkeys(found))


def _funding(record, facts, pages) -> list[str]:
    held: list[str] = []
    for part in record.funding_components:
        name = f'component:{part.id}'
        fact = lambda kind: facts.find(f'{name}.{kind}')
        shown = ' '.join([part.description or '', *part.conditions, part.period or ''])
        described = [s for quote in _quotes(fact('description')) for s in sentences(quote)]
        relation = [s for quote in _quotes(fact('funding_relationship')) for s in sentences(quote)]
        priced = [s for quote in _quotes(fact('amount')) for s in sentences(quote) if part.amount is not None and amount_in_text(part.amount, s)]
        carrying = priced or described
        if part.kind.value != 'upfront_cost' and part.amount is None and not (part.description or '').strip():
            held.append(f'{name}: this benefit says nothing; describe it from the source or leave it out')
        fees = part.kind.value == 'tuition' or part.relationship.value == 'tuition_reduction'

        if part.relationship.value == 'loan' and _any(CONDITIONAL_LOAN, relation):
            held.append(f'{name}.funding_relationship: the source calls this a loan only in stated circumstances; '
                        'record it as a grant and give the repayment rule in its conditions')
        if _any(FORGIVABLE, relation + carrying) and not FORGIVABLE.search(shown):
            held.append(f'{name}.conditions: the source says the money can be forgiven; the conditions must say when')
        if not fees and any(paid_to_others(s, part.amount if priced else None) for s in carrying):
            held.append(f'{name}: the source pays this to a department, supervisor or institution, not to the student; it is not a student benefit, so leave it out')
        if part.kind.value != 'upfront_cost' and part.relationship.value == 'not_stated' and carrying and all(EXTRA_COST.search(s) for s in carrying):
            held.append(f'{name}: the source describes a cost that is extra or not covered, not a benefit; leave it out or use the kind "upfront_cost"')
        if part.kind.value == 'living_support' and _any(RESEARCH_MONEY, carrying) and not _any(LIVING_MONEY, carrying):
            held.append(f'{name}: the source calls this research or project money, not living support; use the kind "other"')
        clauses = [c for s in carrying for c in _clauses(s)]
        own = [c for c in clauses if part.amount is not None and amount_in_text(part.amount, c)] or [_closest(part.description or '', clauses)]
        if all(ONE_TIME.search(c) for c in own) and not ONE_TIME.search(shown):
            held.append(f'{name}.description: the source says this is a one-time payment; the description must say so')
        if part.amount is not None and not SAYS_MAXIMUM.search(shown):
            for sentence in priced:
                for number in re.finditer(r'\d[\d, ]*(?:\.\d{1,2})?', sentence):
                    if amount_in_text(part.amount, number.group().strip(' ,')) and MAXIMUM_AFTER.match(sentence[number.end():]):
                        held.append(f'{name}.amount: the source says this figure is a maximum; the description must say so')
        period = part.period or ''
        if period and any(m['often'].casefold() in period.casefold() and not PER_TIME.search(s[:m.start()] + ' ' + s[m.end():])
                          for s in carrying for m in AWARDED_EVERY.finditer(s)):
            held.append(f'{name}.period: the source says how often awards are made, not that the money is paid every year; use null')
        if part.amount is not None and any(RECENT_VALUE.search(s) for s in priced):
            held.append(f'{name}.amount: the source gives this only as a recent value; use null and say so in the description')
        if part.amount is None:
            held.extend(_bare_figures(name, f'{shown}', described))
        held.extend(_guarantee(f'{name}.description', shown, _quotes(fact('description'), fact('conditions'))))
    held.extend(_guarantee('record.summary', record.summary, _quotes(*facts.facts)))

    everything = ' '.join([record.summary, *(' '.join([c.description or '', *c.conditions]) for c in record.funding_components),
                           *(r.requirement for r in record.eligibility_rules)])
    if not SAYS_REPAY.search(everything) and all(c.relationship.value != 'loan' for c in record.funding_components):
        for sentence in (s for page in pages for s in sentences(page.body)):
            if CONDITIONAL_LOAN.search(sentence) or REPAYMENT.search(sentence):
                held.append(f'the record leaves out that the money may have to be repaid: "{sentence[:240]}"; add it to the conditions of the benefit')
                break
    return held


def _bare_figures(name: str, shown: str, described: list[str]) -> list[str]:
    """A figure given only in words must keep the currency and the period its source prints with it."""

    held = []
    for sentence in (AWARDED_EVERY.sub('', s) if AWARDED_EVERY.search(s) else s for s in described):
        for figure in FIGURE.finditer(sentence):
            number = figure['number'].rstrip(',')
            if len(number) < 3 or not re.search(rf'(?<!\d){re.escape(number)}(?!\d)', shown):
                continue
            if figure['currency'] and figure['currency'] not in shown:
                held.append(f"{name}.description: the source gives {number} in {figure['currency']}; keep the currency")
            if PER_TIME.search(figure['after']) and not PER_TIME.search(shown):
                held.append(f'{name}.description: the source says what period {number} covers; keep it')
    return held


def _guarantee(name: str, shown: str, quotes: list[str]) -> list[str]:
    if not GUARANTEE.search(shown) or NO_GUARANTEE.search(shown):
        return []
    if any(GUARANTEE.search(s) and not NO_GUARANTEE.search(s) for quote in quotes for s in sentences(quote)):
        return []
    return [f'{name}: says something is guaranteed, but the source does not guarantee it']


def _row_of(value: str, quote: str) -> str:
    wanted = ' '.join(value.split()).casefold()
    return next((s for s in sentences(quote) if wanted in ' '.join(s.split()).casefold()), quote)


def marked_estimate(row: str, value: str, body: str) -> bool:
    """A footnote sign on the row, or on the heading of the value's own column, that a note explains as an estimate."""

    lines = [line.strip() for line in body.splitlines() if line.strip()]
    marked = {m.group() for m in FOOTNOTE.finditer(row)}
    if '|' in row and row in lines:
        top = lines.index(row)
        while top > 0 and '|' in lines[top - 1]:
            top -= 1
        column = next((i for i, cell in enumerate(row.split('|')) if value.casefold() in cell.casefold()), None)
        heading = lines[top].split('|')
        if column is not None and column < len(heading):
            marked |= {m.group() for m in FOOTNOTE.finditer(heading[column])}
    for line in lines:
        note = FOOTNOTE.match(line)
        if note and note.group() in marked and line != row and (ESTIMATE.search(line) or SAYS_ESTIMATE.match(line[note.end():].strip())):
            return True
    return False


def _years(text: str) -> list[int]:
    found = []
    for match in YEARS.finditer(text):
        found.append(int(match.group(1)))
        if match.group(2):
            found.append(int(match.group(2)) if len(match.group(2)) == 4 else 2000 + int(match.group(2)))
    return found


def _deadlines(record, facts, snapshots) -> list[str]:
    held: list[str] = []
    seen: dict[tuple, str] = {}
    for entry in record.rounds:
        name = f'round:{entry.id}'
        deadline, stage_fact = facts.find(f'{name}.deadline'), facts.find(f'{name}.stage')
        if stage_fact and stage_fact.value not in (None, 'nomination') and re.search(r'\bnominat', entry.label, re.I):
            held.append(f'{name}.stage: the label names a nomination, so the stage must be "nomination"')
        intake = facts.find(f'{name}.intake')
        if entry.intake and intake and intake.readings and all(WHEN_TO_APPLY.search(q) for q in _quotes(intake)):
            held.append(f'{name}.intake: the source gives this as when to apply, not when study starts; mark the intake not stated')
        if deadline is None or deadline.state is not FactState.STATED or not deadline.value:
            continue
        stage = stage_fact.value if stage_fact and stage_fact.state is FactState.STATED else None
        label, value = entry.label, deadline.value
        shown = f'{label} {value}'
        same = (label.casefold(), entry.intake, entry.route, stage)
        if seen.setdefault(same, value) != value:
            held.append(f'{name}.deadline: the record gives two dates for the same round, {seen[same]!r} and {value!r}; '
                        'name what each is for, or mark the deadline conflicting')
        for reading in deadline.readings:
            page = snapshots.get(reading.snapshot_id)
            row = _row_of(value, reading.excerpt)
            before = row[:row.casefold().find(value.casefold())] if value.casefold() in row.casefold() else row
            if not SAYS_ESTIMATE.search(shown) and (ESTIMATE.search(row) or (page and marked_estimate(row, value, page.body))):
                held.append(f'{name}.label: the source marks this date as an estimate; the label must end with "(estimated date)"')
            if LATER_STAGE.search(row) and not LATER_STAGE.search(label):
                held.append(f'{name}.label: the source gives this date for a later step, not the first application; the label must name that step')
            elif LATER_PAPERS.search(before) and not APPLYING.search(before) and not LATER_PAPERS.search(label):
                held.append(f'{name}.label: the source gives this date for transcripts, references or documents, a later step; the label must name it')
            sender = BODY_SENDS.search(row)
            nominated = (NOMINATING.search(row) and not APPLYING.search(before)) or (sender and not re.search(rf'\b{_PERSON}\b', sender.group('who'), re.I))
            if nominated and stage != 'nomination' and not LABEL_NOMINATION.search(label):
                held.append(f'{name}.stage: this date is for a department, supervisor or institution to send its nomination, not for the student; use the stage "nomination"')
            if stage == 'scholarship' and ADMISSION.search(row) and not AWARD.search(row):
                held.append(f'{name}.stage: the quoted line is about applying for admission, not for the scholarship; use the stage "admission"')
            if page and not _years(shown) and not _years(entry.intake or ''):
                lines = [line for line in page.body.splitlines() if line.strip()]
                at = next((i for i, line in enumerate(lines) if row in line), 0)
                headings = [line for line in lines[max(0, at - 3):at] if len(line) < 80 and CYCLE_HEADING.search(line)]
                years = _years(row) or (_years(headings[-1]) if headings else [])
                if years and max(years) < page.retrieved_at.year:
                    held.append(f'{name}.deadline: the source gives this date for an earlier cycle ({max(years)}); mark the deadline not stated unless a current one is given')
    return held


def _only_preference(claim: str, source: str) -> bool:
    """Whether every part of the claim rests on a preference.

    One line often holds both: "Be a resident of Canada; preference will be given
    to those born in Nova Scotia." The first half is a requirement.
    """

    if not PREFERENCE.search(source) or MANDATORY.search(source):
        return False
    parts = [p for p in re.split(r';\s', source) if p.strip()]
    return all(PREFERENCE.search(_closest(piece, parts)) for piece in re.split(r';\s', claim) if piece.strip())


def _levels(record, facts) -> list[str]:
    """A cited line that opens the award to both kinds of master's degree needs both in the record."""

    shown = {p.degree_level.value for p in record.programmes}
    if shown & {'taught_master', 'research_master'} and not {'taught_master', 'research_master'} <= shown:
        for fact in facts.facts:
            if fact.kind.value in ('programme', 'eligibility_restriction') and _any(BOTH_MASTERS, [q for q in _quotes(fact) if not HELD_BEFORE.search(q)]):
                return ["programmes: the source names both research and professional or coursework master's degrees; record both levels"]
    return []


def _eligibility(record, facts) -> list[str]:
    held: list[str] = []
    everything = _words(' '.join([record.summary, *(r.requirement for r in record.eligibility_rules)]))
    for rule in record.eligibility_rules:
        name = f'rule:{rule.id}'
        quotes = _quotes(facts.find(f'{name}.eligibility_restriction'))
        if not quotes:
            continue
        claim, whole = rule.requirement, ' '.join(quotes)
        source = _closest(claim, [s for quote in quotes for s in sentences(quote)])
        if rule.blocking and _only_preference(claim, source):
            held.append(f'{name}: the source states a preference, not a requirement; set blocking to false and keep the wording of the preference')
        if not rule.blocking and MANDATORY.search(source) and not PREFERENCE.search(source) and not MANDATORY.search(claim) and not PERMISSION.search(claim):
            held.append(f'{name}: the source states this as mandatory, but the record shows it as optional')
        exception = EXCEPTION.search(source)
        named = _words(source[exception.end():].partition(';')[0]) if exception else set()
        if exception and not SAYS_EXCEPTION.search(claim) and len(named & everything) * 2 < max(1, len(named)):
            held.append(f'{name}: the quoted lines give an exception that the requirement leaves out')
        if rule.kind.value == 'nationality' and RESIDENT.search(whole) and not NATIONAL.search(whole):
            held.append(f'{name}: the source is about where the applicant lives, not nationality; use the kind "residence"')
        if rule.kind.value == 'residence' and NATIONAL.search(whole) and not RESIDENT.search(whole):
            held.append(f'{name}: the source is about nationality, not where the applicant lives; use the kind "nationality"')
        if CLAIMS_INTERNATIONAL.search(claim) and not INTERNATIONAL.search(whole):
            held.append(f'{name}: the requirement speaks of international applicants, but the quoted lines do not')
    return held


__all__ = ['LATER_PAPERS', 'LATER_STAGE', 'marked_estimate', 'paid_to_others', 'semantic_problems', 'sentences']
