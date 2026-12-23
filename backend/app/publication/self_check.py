"""Deterministic self-check of an extraction proposal, and one automatic retry.

``mechanical`` asks the code gate what it would decide if every claim were
supported. Its problems are facts about the proposal and the retained text —
a quote that does not state its value, a missing or repeated field — and no
evidence checker could fix them. They are cheap to compute and exact, so they
can be returned to the extractor before the separate checker runs.

``self_correcting`` wraps an extraction pass: when the first proposal has
mechanical problems it asks once more, with the problems listed. It cannot
publish or mark anything supported: the retried proposal still goes through
the independent checker and the full gate. Its metadata records how many
attempts were made, so measurement can tell first-try passes from retried ones.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import ValidationError

from app.publication.candidate import ExtractionProposal, ExtractionRefused, extract_candidate
from app.publication.contracts import OmissionCheck, SourceSnapshot
from app.publication.draft import DraftRefused
from app.publication.evidence_check import Adjudication, EvidenceCheckRefused, check_candidate
from app.publication.facts import FactState, required_fact_keys
from app.publication.gates import evaluate
from app.publication.register import load_register

MAX_PROBLEMS = 40


def describe(error: BaseException) -> str:
    """One line per error; pydantic errors keep their field paths."""
    if isinstance(error, ValidationError):
        head = '; '.join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()[:8])
    else:
        lines = str(error).strip().splitlines()
        head = lines[0] if lines else ''
    return f'{type(error).__name__}: {head}'[:600]


def mechanical(proposal_raw: object, snapshots: list[SourceSnapshot]) -> dict:
    """Code-gate outcome assuming every claim were supported (no model call)."""
    if not isinstance(proposal_raw, dict):
        return {'ok': False, 'stage': 'proposal_schema', 'reasons': ['the output is not a JSON object']}
    try:
        proposal = ExtractionProposal.model_validate(proposal_raw)
    except ValidationError as error:
        return {'ok': False, 'stage': 'proposal_schema', 'reasons': [describe(error)]}
    by_id = {s.id: s for s in snapshots}
    try:
        candidate = extract_candidate(proposal, by_id)
    except (ExtractionRefused, ValidationError, ValueError) as error:
        return {'ok': False, 'stage': 'candidate', 'reasons': _candidate_problems(proposal, by_id) or [describe(error)]}
    record = candidate.opportunity

    def year(subject):
        fact = candidate.facts.find(subject + '.rate_year')
        return fact.value if fact and fact.state is FactState.STATED else None

    try:
        verdicts = []
        for fact in candidate.facts.stated:
            route = next((r.route for r in record.rounds if fact.subject == f'round:{r.id}'), None)
            rounds = (fact.subject.split(':', 1)[1],) if fact.subject.startswith('round:') else ()
            for reading in fact.readings:
                verdicts.append(Adjudication(
                    fact=fact.key, snapshot_id=reading.snapshot_id, evidence_id=reading.evidence_id,
                    excerpt=reading.excerpt, result='supported',
                    applies_to={'scholarship': record.scheme_name, 'rounds': rounds,
                                'rate_year': year(fact.subject), 'application_route': route,
                                'note': 'mechanical check: support assumed'}))
        report = check_candidate(candidate, verdicts, checked_at=datetime.now(UTC),
                                 omissions=[OmissionCheck(fact=f.key, stated=False) for f in candidate.facts.unspecified])
    except (EvidenceCheckRefused, ValidationError, ValueError) as error:
        return {'ok': False, 'stage': 'evidence_check', 'reasons': [describe(error)]}
    decision = evaluate(record, report, {s.id: s for s in snapshots}, register=load_register())
    # An open review finding is a correct hold, not an extraction defect.
    defects = [r for r in decision.reasons if 'open review finding' not in r]
    return {'ok': not defects, 'stage': 'decided', 'decision': decision.decision.value,
            'reasons': list(decision.reasons), 'defects': defects}


def _candidate_problems(proposal: ExtractionProposal, by_id: dict) -> list[str]:
    """Every per-fact refusal and missing field, not just the first one raised."""
    problems = []
    for fact in proposal.facts:
        try:
            extract_candidate(proposal.model_copy(update={'facts': (fact,)}), by_id)
        except (ExtractionRefused, ValidationError, ValueError) as error:
            problems.append(describe(error))
    present = {fact.key for fact in proposal.facts}
    problems += [f'{key}: the candidate records no material fact for this field'
                 for key in required_fact_keys(proposal.opportunity) if key not in present]
    return list(dict.fromkeys(problems))


class SelfCorrecting:
    """An extraction pass that retries with its own mechanical problems listed."""

    def __init__(self, extractor, retries: int = 1):
        self.extractor, self.retries = extractor, retries
        self.last_metadata: dict = {}
        self.last_draft: object = None

    def __call__(self, payload: dict) -> object:
        snapshots = [SourceSnapshot.model_validate(s) for s in payload.get('snapshots', [])]
        self.last_metadata = {}
        attempts, usages, problems_seen, outputs, retry_error = 0, [], [], [], None
        current = payload
        output, refusal = None, None
        while True:
            attempts += 1
            try:
                output, refusal = self.extractor(current), None
                check = mechanical(output, snapshots)
                problems = check.get('defects', check['reasons'])
            except DraftRefused as error:
                refusal, problems = error, error.problems
            except Exception as error:
                if attempts == 1:
                    raise
                # A failed retry leaves the refused first proposal as the result.
                retry_error = describe(error)
                usages.append(getattr(self.extractor, 'last_metadata', {}).get('usage'))
                break
            outputs.append(None if refusal else output)
            usages.append(getattr(self.extractor, 'last_metadata', {}).get('usage'))
            problems_seen.append(problems[:MAX_PROBLEMS])
            if not problems or attempts > self.retries:
                break
            self.last_draft = getattr(self.extractor, 'last_draft', None) or output
            current = {**payload, 'previous_attempt': self.last_draft, 'problems': problems[:MAX_PROBLEMS]}
        self.last_draft = getattr(self.extractor, 'last_draft', None) or output
        self.last_metadata = {
            'adapter': 'self-correcting',
            'inner': getattr(self.extractor, 'last_metadata', {}),
            'attempts': attempts,
            'problems_by_attempt': problems_seen,
            'outputs_by_attempt': outputs,
            'retry_error': retry_error,
            'usage': _sum_usage(usages),
        }
        if refusal is not None:
            raise refusal
        return output


def _sum_usage(usages):
    keys = ('input_tokens', 'output_tokens', 'total_tokens')
    present = [u for u in usages if u]
    return {k: sum(u.get(k, 0) for u in present) for k in keys} if present else None


__all__ = ['SelfCorrecting', 'describe', 'mechanical']
