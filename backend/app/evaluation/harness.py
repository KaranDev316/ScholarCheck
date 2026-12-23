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
import os
import re
import subprocess
import traceback
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Callable

from app.collect.snapshot import load_artifact
from app.publication.candidate import ExtractionRefused
from app.publication.contracts import SourceSnapshot
from app.publication.evidence_files import directory as evidence_directory
from app.publication.self_check import SelfCorrecting, describe, mechanical

ROOT = Path(__file__).resolve().parents[3]
# Full pages and earlier model output are kept in controlled storage, not in the repository.
EVIDENCE = evidence_directory()
CASES_FILE = ROOT / 'content/benchmark/cases.json'
# The same pages in each rendering. html-text/2 copies are benchmark inputs only.
SNAPSHOT_DIRS = {'html-text/1': EVIDENCE / 'retained',
                 'html-text/2': EVIDENCE / 'benchmark-pages'}
SNAPSHOT_KEYS = {'html-text/1': 'snapshots', 'html-text/2': 'snapshots_v2'}

STAGES = ('extraction_call', 'proposal_schema', 'candidate', 'checker_call',
          'checker_schema', 'evidence_check', 'decided')
VALUE_KINDS = ('amount', 'currency', 'rate_year', 'deadline', 'intake', 'period',
               'coverage', 'funding_relationship', 'stage')

JsonPass = Callable[[dict], object]


# --------------------------------------------------------------------- cases
def load_cases(path: Path = CASES_FILE) -> list[dict]:
    return json.loads(path.read_text())['cases']


def case_snapshots(case: dict, parser: str = 'html-text/1') -> list[SourceSnapshot]:
    return [load_artifact(SNAPSHOT_DIRS[parser] / name).snapshot for name in case[SNAPSHOT_KEYS[parser]]]


def case_identity(case: dict) -> dict:
    """Which award the case is about; a queue candidate carries the same thing."""
    from app.publication.draft import identity_of
    return case.get('identity') or identity_of(reference_proposal(case)['opportunity'])


def reference_proposal(case: dict) -> dict | None:
    return json.loads((EVIDENCE / case['reference']).read_text()) if case.get('reference') else None


# ------------------------------------------------------------ offline checks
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
    # Model output uses camelCase keys; references use the Python names.
    names = {'programmes': 'programmes', 'rounds': 'rounds',
             'eligibility_rules': 'eligibilityRules', 'funding_components': 'fundingComponents'}
    return {name: len(opportunity.get(name) or opportunity.get(alias) or []) for name, alias in names.items()}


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


def run_case(case: dict, extractor: JsonPass, checker: JsonPass, audit: Path,
             parser: str = 'html-text/1', targeted: bool = False, repairs: int = 0) -> dict:
    """One unassisted pipeline run; never raises for a pipeline failure."""
    from app.publication.pipeline import validate

    snapshots = case_snapshots(case, parser)
    started = datetime.now(UTC)
    error = None
    decision = None
    try:
        _, _, decision = validate(snapshots, extractor, checker, audit,
                                  target=case['target']['award'] if targeted else None,
                                  identity=case_identity(case), study_levels=case['target']['degree_levels'], repairs=repairs)
    except Exception as caught:  # every failure is a measured outcome
        error = caught
    stage = _stage_from_audit(audit, error)
    result = {
        'case': case['id'], 'parser': parser, 'expected': case['expected'], 'stage': stage,
        'decision': decision.decision.value if decision else None,
        'reasons': list(decision.reasons) if decision else [],
        'error': describe(error) if error else None,
        'seconds': round((datetime.now(UTC) - started).total_seconds(), 1),
        'audit': str(audit),
    }
    tried = audit / 'attempts.json'
    result['checked_attempts'] = json.loads(tried.read_text()) if tried.exists() else []
    # Every extra extraction counts as a retry, whether code or the checker asked for it.
    calls = [json.loads(p.read_text()) for p in audit.glob('*-call.json')]
    result['extractions'] = sum(c.get('attempts', 1) for c in calls if 'attempts' in c)
    result['first_try'] = result['decision'] == 'publish' and result['extractions'] == 1
    result['within_one_retry'] = result['decision'] == 'publish' and result['extractions'] <= 2
    usage = audit / 'usage.json'
    result['tokens'] = json.loads(usage.read_text()).get('totals', {}).get('total_tokens') if usage.exists() else None
    result['targeted'] = targeted
    result.update(offline_measures(case, audit, snapshots))
    result['correct'] = is_correct(result)
    return result


def is_correct(result: dict) -> bool:
    """The expected decision; a targeted run must also be about the target award."""
    if result['decision'] != result['expected']:
        return False
    return not result.get('targeted') or result.get('on_target') is True


def on_target(raw: object, case: dict) -> bool | None:
    """Whether a proposal is about the case's award; None when it cannot be told."""
    target = case.get('target')
    record = raw.get('opportunity') if isinstance(raw, dict) else None
    if not target or not isinstance(record, dict):
        return None
    name = str(record.get('scheme_name') or record.get('schemeName') or '').casefold()
    levels = {p.get('degree_level') or p.get('degreeLevel') for p in record.get('programmes') or []}
    return (any(term.casefold() in name for term in target['scheme_terms'])
            and bool(levels) and levels <= set(target['degree_levels']))


def offline_measures(case: dict, audit: Path, snapshots: list[SourceSnapshot] | None = None) -> dict:
    output = audit / 'extraction-output.json'
    if not output.exists():
        return {'mechanical': None, 'score': None, 'on_target': None, 'attempts': None, 'by_attempt': []}
    raw = json.loads(output.read_text())
    if snapshots is None:  # rescoring: use the pages this run actually read
        snapshots = [SourceSnapshot.model_validate(s) for s in json.loads((audit / 'snapshots.json').read_text())]
    reference = reference_proposal(case)

    def measure(output):
        return {'mechanical': mechanical(output, snapshots), 'on_target': on_target(output, case),
                'score': score(output, reference) if reference and isinstance(output, dict) else None}

    call = audit / 'extraction-call.json'
    metadata = json.loads(call.read_text()) if call.exists() else {}
    outputs = metadata.get('outputs_by_attempt') or [raw]
    return {**measure(raw), 'attempts': metadata.get('attempts', 1), 'retry_error': metadata.get('retry_error'),
            'by_attempt': [measure(output) for output in outputs]}


# ------------------------------------------------------------------- summary
def _attempt_ok(result: dict, index: int) -> bool:
    attempts = result.get('by_attempt') or []
    return bool(attempts and attempts[index]['mechanical']['ok'])


def _reason_counts(measures) -> list:
    """Code-check failures grouped by field and message, ids and quoted values removed."""
    counts = Counter()
    for measure in measures:
        check = measure['mechanical']
        for reason in check.get('defects', check['reasons']):
            text = re.sub(r"\b(component|round|rule|programme):[\w-]+", r'\1', reason)
            text = re.sub(r"\bev-[\w-]+", 'evidence', text)
            text = re.sub(r"'[^']*'", '…', text)
            counts[text[:160]] += 1
    return counts.most_common(15)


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
        'unassisted_publish_rate': rate(publish_cases, lambda r: r['correct']),
        'first_try_publish_rate': rate(publish_cases, lambda r: r['correct'] and (r.get('attempts') or 1) == 1),
        'correct_hold_rate': rate(hold_cases, lambda r: r['decision'] == 'hold'),
        'correct_outcome_rate': rate(results, lambda r: r['correct']),
        'mechanical_pass_rate': rate(publish_cases, lambda r: bool(r.get('mechanical') and r['mechanical']['ok'])),
        'first_try_mechanical_rate': rate(publish_cases, lambda r: _attempt_ok(r, 0)),
        'on_target_rate': rate(publish_cases, lambda r: r.get('on_target') is True),
        'retried_runs': sum((r.get('attempts') or 1) > 1 for r in results),
        'first_try_reasons': _reason_counts(r['by_attempt'][0] for r in results if r.get('by_attempt')),
        'final_reasons': _reason_counts(r['by_attempt'][-1] for r in results if r.get('by_attempt')),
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
    for key in ('unassisted_publish_rate', 'first_try_publish_rate', 'correct_hold_rate', 'correct_outcome_rate',
                'first_try_mechanical_rate', 'mechanical_pass_rate', 'on_target_rate', 'retried_runs', 'mean_value_recall', 'mean_tokens'):
        lines.append(f'| {key.replace("_", " ")} | {summary[key]} |')
    lines += ['', '## Funnel (stage reached)', '', '| Stage | Runs |', '|---|---|']
    lines += [f'| {stage} | {count} |' for stage, count in summary['funnel'].items()]
    lines += ['', '## Per case', '', '| Case | Runs | Correct | Mechanical OK | Stages |', '|---|---|---|---|---|']
    for case, entry in summary['per_case'].items():
        stages = ', '.join(f'{k}: {v}' for k, v in entry['stages'].items())
        lines.append(f"| {case} | {entry['runs']} | {entry['correct']} | {entry['mechanical_ok']} | {stages} |")
    lines += ['', '## Top failures', '']
    lines += [f'- {count}× {text}' for text, count in summary['top_failures']] or ['- none']
    for title, key in (('Code-check failures, first try', 'first_try_reasons'),
                       ('Code-check failures, final attempt', 'final_reasons')):
        lines += ['', f'## {title}', '']
        lines += [f'- {count}× {text}' for text, count in summary[key]] or ['- none']
    return '\n'.join(lines) + '\n'


def write_summary(results: list[dict], out: Path, label: str) -> dict:
    summary = summarise(results)
    (out / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    (out / 'summary.md').write_text(markdown(summary, label))
    return summary


def approve_for_this_run(hosts: list[str]) -> None:
    """Let the gate accept more providers in this process only.

    In production an operator approves a provider before any candidate from it
    runs. A held-out cohort has to be judged under the same condition, without
    adding its providers to the catalogue's own list.
    """
    from app.publication.gates import evaluate
    defaults = evaluate.__kwdefaults__ or {}
    if 'approved_hosts' in defaults:
        defaults['approved_hosts'] = (*defaults['approved_hosts'], *hosts)
    else:
        names = evaluate.__code__.co_varnames[:evaluate.__code__.co_argcount]
        values = list(evaluate.__defaults__)
        at = names.index('approved_hosts') - (len(names) - len(values))
        values[at] = (*values[at], *hosts)
        evaluate.__defaults__ = tuple(values)


# ----------------------------------------------------------------------- CLI
def _live_adapters():
    from app.publication.model_pass import configured_pass, missing_configuration
    extractor, checker = configured_pass('EXTRACT'), configured_pass('CHECK')
    if extractor is None or checker is None:
        raise SystemExit(f"Set {', '.join(missing_configuration())} first.")
    return extractor, checker


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    run = sub.add_parser('run', help='live unassisted runs (spends model tokens)')
    run.add_argument('--cases', type=Path, default=CASES_FILE, help='another case file, for example a held-out cohort')
    run.add_argument('--pages', type=Path, help='where that file\'s retained pages are kept')
    run.add_argument('--repairs', type=int, default=1, help='repairs after a refusal, as in production (0 = none)')
    run.add_argument('--approve-host', action='append', default=[], help='accept this provider in this run only')
    run.add_argument('--repeats', type=int, default=1)
    run.add_argument('--case', action='append', help='limit to these case ids')
    run.add_argument('--out', type=Path)
    run.add_argument('--untargeted', action='store_true', help='do not tell the extractor which award is wanted')
    run.add_argument('--parser', choices=sorted(SNAPSHOT_DIRS), default='html-text/2')
    run.add_argument('--retries', type=int, default=1, help='automatic extraction retries (0 = first try only)')
    rescore = sub.add_parser('rescore', help='recompute offline measures and summary of a saved run')
    rescore.add_argument('directory', type=Path)
    sub.add_parser('offline', help='mechanical check and self-score of every reference proposal')
    args = parser.parse_args(argv)

    cases = load_cases(getattr(args, 'cases', CASES_FILE))
    if getattr(args, 'pages', None):
        SNAPSHOT_DIRS[args.parser] = args.pages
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
            result['correct'] = is_correct(result)
        (args.directory / 'results.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in results))
        print(markdown(write_summary(results, args.directory, args.directory.name), args.directory.name))
        return

    approve_for_this_run(args.approve_host)
    extractor, checker = _live_adapters()
    if args.retries:
        extractor = SelfCorrecting(extractor, args.retries)
    selected = [c for c in cases if not args.case or c['id'] in args.case]
    label = datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')
    out = args.out or ROOT / 'var/eval' / label
    out.mkdir(parents=True, exist_ok=False)
    (out / 'config.json').write_text(json.dumps({
        'parser': args.parser, 'retries': args.retries, 'repairs': args.repairs, 'cases': str(args.cases), 'approved_for_this_run': args.approve_host, 'targeted': not args.untargeted, 'repeats': args.repeats,
        'extract_model': os.getenv('EXTRACT_MODEL'), 'check_model': os.getenv('CHECK_MODEL'),
        'commit': subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip(),
    }, indent=2) + '\n')
    results = []
    with (out / 'results.jsonl').open('w') as sink:
        for repeat in range(args.repeats):
            for case in selected:
                result = run_case(case, extractor, checker, out / f"{case['id']}-{repeat + 1}", args.parser,
                                  targeted=not args.untargeted, repairs=args.repairs)
                result['repeat'] = repeat + 1
                results.append(result)
                sink.write(json.dumps(result) + '\n')
                sink.flush()
                print(f"{case['id']} #{repeat + 1}: {result['stage']} "
                      f"{result['decision'] or result['error']}", flush=True)
    print(markdown(write_summary(results, out, label), label))


if __name__ == '__main__':
    main()
