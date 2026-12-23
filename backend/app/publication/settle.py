"""Settling a dispute by claiming less.

Most records that an evaluation held had one disputed field left after the repairs:
whether tuition is covered in full, whether insurance is "a grant", whether a tenure
that the record prints in a condition is also the period of the amount. A student is
not misled by a record that leaves such a field open, so the claim is taken back and
the gate decides again. Nothing here adds a claim or answers for the checker: the
checker said that the lines do not state the claim, and that is what the record then
says. A dispute about a date, a figure, a level or a rule is never settled this way.
"""

import re

from app.publication.candidate import ExtractionProposal
from app.publication.contracts import CheckResult, OmissionCheck

REPAID = re.compile(r'\bloans?\b|\brepa(?:y|id|yment|yable)|\brefund', re.I)
LENGTH = re.compile(r'\b(\d+|one|two|three|four|five|six|full)[- ](?:academic )?(year|semester|term|month|week)s?\b', re.I)
NUMBER = {w: str(n) for n, w in enumerate(('one', 'two', 'three', 'four', 'five', 'six'), 1)}
START = re.compile(r'\b(january|february|march|april|may|june|july|august|september|october|november|december|fall|autumn|winter|spring)\s+(20\d\d)\b|\b(20\d\d)\s?[-–/]\s?(?:20)?(\d\d)\b', re.I)


def _lengths(text: str) -> set:
    return {(NUMBER.get(n.casefold(), n.casefold()), unit.casefold()) for n, unit in LENGTH.findall(text or '')}


def _starts(text: str) -> set:
    return {tuple(x.casefold() for x in found if x) for found in START.findall(text or '')}


# "To help with living costs" is a contribution. The record shows it as partial cover, in its own words.
HELPS = re.compile(r'\bhelps? (?:\w+ ){0,3}(?:with|towards?|cover|meet|started)\b|\bcontribut|\btowards\b|\bassist(?:s|ance)? (?:\w+ )?with\b|\ballowance for (?:[\w,]+ ){0,3}accommodations?\b', re.I)
COST_KINDS = {'tuition', 'living_support', 'travel'}


def _answered(entry: OmissionCheck, record, last: bool = False) -> bool:
    """The checker reports as left out what the record prints in another field.

    After a repair (``last``) a described benefit without a cover claim is enough: students then
    see "not confirmed" and the provider's own words.
    """

    subject, _, kind = entry.fact.rpartition('.')
    said, name = entry.detail or entry.excerpt or '', subject.partition(':')[2]
    part = next((c for c in record.funding_components if c.id == name), None)
    if kind == 'coverage':
        return bool(part and part.kind.value in COST_KINDS and part.description and (last or HELPS.search(said)))
    if kind == 'period':
        return bool(part and _lengths(said) and _lengths(said) <= _lengths(' '.join([part.description or '', *part.conditions])))
    if kind == 'intake':
        shown = ' '.join([record.summary, *(p.name for p in record.programmes), *(r.requirement for r in record.eligibility_rules),
                          *(f'{r.label} {r.route or ""}' for r in record.rounds)])
        return bool(_starts(said) and _starts(said) <= _starts(shown))
    return False


def settle(proposal: ExtractionProposal, verdicts: list, omissions: list[OmissionCheck], disputed: dict[str, str] | None = None, *, last: bool = False) -> tuple[ExtractionProposal, list, list] | None:
    """The same proposal without its disputed open-able fields, or None when there is nothing to settle.

    ``disputed`` names further fields to take back, with the reason: cover that the blind
    reader found to be only for some holders.
    """

    raw = proposal.model_dump(mode='json')
    record, components = raw['opportunity'], {f"component:{c['id']}": c for c in raw['opportunity']['funding_components']}
    taken = dict(disputed or {})
    for v in verdicts:
        subject, _, kind = v.fact.rpartition('.')
        if v.result is CheckResult.SUPPORTED or subject not in components or kind not in ('coverage', 'funding_relationship'):
            continue
        part = components[subject]
        words = ' '.join([v.excerpt or '', part['description'] or '', *part['conditions']])
        if kind == 'funding_relationship' and REPAID.search(words):
            continue  # whether money must be repaid is never left open quietly
        taken[v.fact] = v.reason or 'the lines do not state this'
    kept = [e.model_copy(update={'stated': False, 'detail': f'The record prints this in another field: {e.detail or e.excerpt}', 'snapshot_id': None, 'excerpt': None})
            if e.fact and e.stated and _answered(e, proposal.opportunity, last) else e for e in omissions]
    if not taken and kept == list(omissions):
        return None

    for fact in raw['facts']:
        key = f"{fact['subject']}.{fact['kind']}"
        if key in taken:
            fact.update(readings=[], reason='The official page does not settle this.')
            if fact['kind'] == 'funding_relationship':
                components[fact['subject']]['relationship'] = 'not_stated'
    cited = {r['evidence_id'] for f in raw['facts'] for r in f['readings']}
    record['evidence'] = [e for e in record['evidence'] if e['id'] in cited]
    for item in [*record['funding_components'], *record['eligibility_rules']]:
        item['evidence_refs'] = [x for x in item['evidence_refs'] if x in cited]
    return (ExtractionProposal.model_validate(raw), [v for v in verdicts if v.fact not in taken],
            [*kept, *(OmissionCheck(fact=key, stated=False, detail=reason) for key, reason in taken.items())])


__all__ = ['settle']
