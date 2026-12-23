"""Unassisted pass-rate benchmark for the extraction pipeline.

A *run* feeds one case's retained snapshots through the real two-pass pipeline
(``pipeline.validate``) with no human edits and records how far it got:

    extraction_call -> proposal_schema -> candidate -> checker_call
    -> checker_schema -> evidence_check -> decided

A run is *correct* when it reaches a gate decision equal to the case's expected
one. The headline number is the unassisted publish rate on cases expected to
publish; holds are reported separately, because holding is easy.

Two offline measures cost no model call and can be recomputed from saved
extraction outputs:

* ``mechanical``: the proposal is turned into a candidate and run through the
  code gate with every claim assumed supported. A failure here can never be
  fixed by the checker, so it isolates extraction and parsing defects.
* ``score``: id-agnostic agreement with a reference proposal on the values that
  matter (amounts, currencies, rate years, deadlines, intakes, periods, coverage,
  relationships, stages), plus structure counts.

Commands (from ``backend``)::

    python -m app.evaluation.harness offline            # references only, free
    python -m app.evaluation.harness run --repeats 3    # live model calls
    python -m app.evaluation.harness rescore var/eval/<run>
"""

from __future__ import annotations

import argparse
import json
import traceback
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Callable

from pydantic import ValidationError

from app.collect.snapshot import load_artifact
from app.publication.candidate import ExtractionProposal, ExtractionRefused, extract_candidate
from app.publication.contracts import SourceSnapshot
from app.publication.evidence_check import Adjudication, EvidenceCheckRefused, check_candidate
from app.publication.facts import FactState
from app.publication.gates import evaluate
from app.publication.register import load_register

ROOT = Path(__file__).resolve().parents[3]
CASES_FILE = ROOT / 'content/benchmark/cases.json'
SNAPSHOT_DIR = ROOT / 'content/snapshots'

STAGES = ('extraction_call', 'proposal_schema', 'candidate', 'checker_call',
          'checker_schema', 'evidence_check', 'decided')
VALUE_KINDS = ('amount', 'currency', 'rate_year', 'deadline', 'intake', 'period',
               'coverage', 'funding_relationship', 'stage')

JsonPass = Callable[[dict], object]


# --------------------------------------------------------------------- cases
def load_cases(path: Path = CASES_FILE) -> list[dict]:
    return json.loads(path.read_text())['cases']


def case_snapshots(case: dict) -> list[SourceSnapshot]:
    return [load_artifact(SNAPSHOT_DIR / name).snapshot for name in case['snapshots']]


def reference_proposal(case: dict) -> dict | None:
    return json.loads((ROOT / case['reference']).read_text()) if case.get('reference') else None


# ------------------------------------------------------------ offline checks
def _first_line(error: BaseException) -> str:
    text = str(error).strip().splitlines()
    head = text[0] if text else ''
    if isinstance(error, ValidationError):
        # The useful part of a pydantic error is the field path and message.
        head = '; '.join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()[:5])
    return f'{type(error).__name__}: {head}'[:500]


def mechanical(proposal_raw: dict, snapshots: list[SourceSnapshot]) -> dict:
    """Code-gate outcome assuming every claim were supported (no model call)."""
    try:
        proposal = ExtractionProposal.model_validate(proposal_raw)
    except ValidationError as error:
        return {'ok': False, 'stage': 'proposal_schema', 'reasons': [_first_line(error)]}
    try:
        candidate = extract_candidate(proposal, {s.id: s for s in snapshots})
    except (ExtractionRefused, ValidationError, ValueError) as error:
        return {'ok': False, 'stage': 'candidate', 'reasons': [_first_line(error)]}
    record = candidate.opportunity

    def year(subject):
        fact = candidate.facts.find(subject + '.rate_year')
        return fact.value if fact and fact.state is FactState.STATED else None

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
    try:
        report = check_candidate(candidate, verdicts, checked_at=datetime.now(UTC))
    except (EvidenceCheckRefused, ValidationError, ValueError) as error:
        return {'ok': False, 'stage': 'evidence_check', 'reasons': [_first_line(error)]}
    decision = evaluate(record, report, {s.id: s for s in snapshots}, register=load_register())
    return {'ok': decision.decision.value == 'publish', 'stage': 'decided',
            'decision': decision.decision.value, 'reasons': list(decision.reasons)}


def _norm(kind: str, value: str) -> str:
    if kind == 'amount':
        try:
            return format(Decimal(value.replace(',', '')).normalize(), 'f')
        except InvalidOperation:
            pass
    return ' '.join(value.replace('_', ' ').split()).casefold()


def _values(proposal: dict) -> Counter:
    found = Counter()
    for fact in proposal.get('facts', []):
        if fact.get('kind') in VALUE_KINDS:
            for value in {_norm(fact['kind'], r['value']) for r in fact.get('readings', [])}:
                found[(fact['kind'], value)] += 1
    return found


def _shape(proposal: dict) -> dict:
    opportunity = proposal.get('opportunity', {})
    return {name: len(opportunity.get(name, []) or [])
            for name in ('programmes', 'rounds', 'eligibility_rules', 'funding_components')}


def score(proposal: dict, reference: dict) -> dict:
    """Id-agnostic agreement with a reference on decision-critical values."""
    got, want = _values(proposal), _values(reference)
    hit = sum((got & want).values())
    missing = sorted(f'{k}={v}' for k, v in (want - got).elements())
    extra = sorted(f'{k}={v}' for k, v in (got - want).elements())
    return {
        'recall': round(hit / sum(want.values()), 3) if want else None,
        'precision': round(hit / sum(got.values()), 3) if got else None,
        'missing': missing, 'extra': extra,
        'shape': _shape(proposal), 'reference_shape': _shape(reference),
    }


# ------------------------------------------------------------------ live run
def _stage_from_audit(audit: Path, error: BaseException | None) -> str:
    if (audit / 'decision.json').exists():
        return 'decided'
    if not (audit / 'extraction-output.json').exists():
        return 'extraction_call'
    if not (audit / 'proposal.json').exists():
        return 'proposal_schema'
    if not (audit / 'checking-output.json').exists():
        return 'candidate' if error is not None and _failed_before_checker(error) else 'checker_call'
    if not (audit / 'adjudications.json').exists():
        return 'checker_schema'
    return 'evidence_check'


def _failed_before_checker(error: BaseException) -> bool:
    """True when the traceback shows the error came from candidate extraction."""
    frames = traceback.extract_tb(error.__traceback__)
    return any(frame.name in ('extract_candidate', '_build_fact', '_build_reading') for frame in frames) \
        or isinstance(error, ExtractionRefused)


def run_case(case: dict, extractor: JsonPass, checker: JsonPass, audit: Path) -> dict:
    """One unassisted pipeline run; never raises for a pipeline failure."""
    from app.publication.pipeline import validate

    snapshots = case_snapshots(case)
    started = datetime.now(UTC)
    error = None
    decision = None
    try:
        _, _, decision = validate(snapshots, extractor, checker, audit)
    except Exception as caught:  # every failure is a measured outcome
        error = caught
    stage = _stage_from_audit(audit, error)
    result = {
        'case': case['id'], 'expected': case['expected'], 'stage': stage,
        'decision': decision.decision.value if decision else None,
        'reasons': list(decision.reasons) if decision else [],
        'error': _first_line(error) if error else None,
        'seconds': round((datetime.now(UTC) - started).total_seconds(), 1),
        'audit': str(audit),
    }
    result['correct'] = result['decision'] == case['expected']
    usage = audit / 'usage.json'
    result['tokens'] = json.loads(usage.read_text()).get('totals', {}).get('total_tokens') if usage.exists() else None
    result.update(offline_measures(case, audit, snapshots))
    return result


def offline_measures(case: dict, audit: Path, snapshots: list[SourceSnapshot] | None = None) -> dict:
    output = audit / 'extraction-output.json'
    if not output.exists():
        return {'mechanical': None, 'score': None}
    raw = json.loads(output.read_text())
    snapshots = snapshots or case_snapshots(case)
    reference = reference_proposal(case)
    return {'mechanical': mechanical(raw, snapshots) if isinstance(raw, dict) else None,
            'score': score(raw, reference) if reference and isinstance(raw, dict) else None}


# ------------------------------------------------------------------- summary
def summarise(results: list[dict]) -> dict:
    publish_cases = [r for r in results if r['expected'] == 'publish']
    hold_cases = [r for r in results if r['expected'] == 'hold']
    funnel = Counter(r['stage'] for r in results)
    failures = Counter((r['error'] or '; '.join(r['reasons'][:1]) or '')[:160]
                       for r in results if not r['correct'])
    recalls = [r['score']['recall'] for r in results if r.get('score') and r['score']['recall'] is not None]
    tokens = [r['tokens'] for r in results if r.get('tokens')]
    per_case = {}
    for r in results:
        entry = per_case.setdefault(r['case'], {'runs': 0, 'correct': 0, 'mechanical_ok': 0, 'stages': Counter()})
        entry['runs'] += 1
        entry['correct'] += r['correct']
        entry['mechanical_ok'] += bool(r.get('mechanical') and r['mechanical']['ok'])
        entry['stages'][r['stage']] += 1
    rate = lambda rows, key: round(sum(1 for r in rows if key(r)) / len(rows), 3) if rows else None
    return {
        'runs': len(results),
        'unassisted_publish_rate': rate(publish_cases, lambda r: r['decision'] == 'publish'),
        'correct_hold_rate': rate(hold_cases, lambda r: r['decision'] == 'hold'),
        'correct_outcome_rate': rate(results, lambda r: r['correct']),
        'mechanical_pass_rate': rate(publish_cases, lambda r: bool(r.get('mechanical') and r['mechanical']['ok'])),
        'mean_value_recall': round(sum(recalls) / len(recalls), 3) if recalls else None,
        'mean_tokens': round(sum(tokens) / len(tokens)) if tokens else None,
        'funnel': {stage: funnel.get(stage, 0) for stage in STAGES},
        'per_case': {k: {**v, 'stages': dict(v['stages'])} for k, v in per_case.items()},
        'top_failures': failures.most_common(10),
    }


def markdown(summary: dict, label: str) -> str:
    lines = [f'# Extraction benchmark — {label}', '',
             f"Runs: {summary['runs']}", '',
             '| Measure | Value |', '|---|---|']
    for key in ('unassisted_publish_rate', 'correct_hold_rate', 'correct_outcome_rate',
                'mechanical_pass_rate', 'mean_value_recall', 'mean_tokens'):
        lines.append(f'| {key.replace("_", " ")} | {summary[key]} |')
    lines += ['', '## Funnel (stage reached)', '', '| Stage | Runs |', '|---|---|']
    lines += [f'| {stage} | {count} |' for stage, count in summary['funnel'].items()]
    lines += ['', '## Per case', '', '| Case | Runs | Correct | Mechanical OK | Stages |', '|---|---|---|---|---|']
    for case, entry in summary['per_case'].items():
        stages = ', '.join(f'{k}: {v}' for k, v in entry['stages'].items())
        lines.append(f"| {case} | {entry['runs']} | {entry['correct']} | {entry['mechanical_ok']} | {stages} |")
    lines += ['', '## Top failures', '']
    lines += [f'- {count}× {text}' for text, count in summary['top_failures']] or ['- none']
    return '\n'.join(lines) + '\n'


def write_summary(results: list[dict], out: Path, label: str) -> dict:
    summary = summarise(results)
    (out / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    (out / 'summary.md').write_text(markdown(summary, label))
    return summary


# ----------------------------------------------------------------------- CLI
def _live_adapters():
    from app.publication.model_pass import configured_pass
    extractor, checker = configured_pass('EXTRACT'), configured_pass('CHECK')
    if extractor is None or checker is None:
        raise SystemExit('Configure EXTRACT_/CHECK_ commands or models and OPENAI_API_KEY first.')
    return extractor, checker


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    run = sub.add_parser('run', help='live unassisted runs (spends model tokens)')
    run.add_argument('--repeats', type=int, default=1)
    run.add_argument('--case', action='append', help='limit to these case ids')
    run.add_argument('--out', type=Path)
    rescore = sub.add_parser('rescore', help='recompute offline measures and summary of a saved run')
    rescore.add_argument('directory', type=Path)
    sub.add_parser('offline', help='mechanical check and self-score of every reference proposal')
    args = parser.parse_args(argv)

    cases = load_cases()
    if args.command == 'offline':
        for case in cases:
            reference = reference_proposal(case)
            if reference is None:
                print(f"{case['id']}: no reference")
                continue
            check = mechanical(reference, case_snapshots(case))
            print(f"{case['id']}: mechanical={'ok' if check['ok'] else check['stage']} "
                  f"self-recall={score(reference, reference)['recall']}")
            for reason in check['reasons'][:5]:
                print('   -', reason)
        return

    if args.command == 'rescore':
        results = [json.loads(line) for line in (args.directory / 'results.jsonl').read_text().splitlines() if line]
        by_id = {c['id']: c for c in cases}
        for result in results:
            result.update(offline_measures(by_id[result['case']], Path(result['audit'])))
        (args.directory / 'results.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in results))
        print(markdown(write_summary(results, args.directory, args.directory.name), args.directory.name))
        return

    extractor, checker = _live_adapters()
    selected = [c for c in cases if not args.case or c['id'] in args.case]
    label = datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')
    out = args.out or ROOT / 'var/eval' / label
    out.mkdir(parents=True, exist_ok=False)
    results = []
    with (out / 'results.jsonl').open('w') as sink:
        for repeat in range(args.repeats):
            for case in selected:
                result = run_case(case, extractor, checker, out / f"{case['id']}-{repeat + 1}")
                result['repeat'] = repeat + 1
                results.append(result)
                sink.write(json.dumps(result) + '\n')
                sink.flush()
                print(f"{case['id']} #{repeat + 1}: {result['stage']} "
                      f"{result['decision'] or result['error']}", flush=True)
    print(markdown(write_summary(results, out, label), label))


if __name__ == '__main__':
    main()
