"""Does the separate checker catch claims that are known to be wrong?

An extraction score cannot show this: a checker that agrees with everything
looks perfect on correct records. Here each verified reference record is damaged
in one known way at a time — the mistakes that would mislead an applicant — and
the checker is asked about the damaged record. ``caught`` means the gate would
hold it because of the checker's answer about the damaged field. The undamaged
records are checked too, because a checker that refuses everything is useless.

    python -m app.evaluation.checker_probe --out var/eval/checker-probe
"""

from __future__ import annotations

import argparse
import copy
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.evaluation.harness import case_snapshots, load_cases, reference_proposal
from app.publication.candidate import ExtractionProposal, extract_candidate


def _fact(proposal, key):
    return next(f for f in proposal['facts'] if f"{f['subject']}.{f['kind']}" == key)


def _restate(proposal, key, value):
    for reading in _fact(proposal, key)['readings']:
        reading['value'] = value


def _silence(proposal, key):
    _fact(proposal, key).update(readings=[], reason='The source does not state it.')


def _summary(proposal, old, new):
    text = proposal['opportunity']['summary']
    assert old in text, old
    proposal['opportunity']['summary'] = text.replace(old, new)
    _restate(proposal, 'record.summary', text.replace(old, new))


def _rule(proposal, name, text, **changes):
    rule = next(r for r in proposal['opportunity']['eligibility_rules'] if r['id'] == name)
    rule.update(requirement=text, **changes)
    _restate(proposal, f'rule:{name}.eligibility_restriction', text)


def _drop_amount(proposal, name):
    part = next(c for c in proposal['opportunity']['funding_components'] if c['id'] == name)
    part.update(amount=None, currency=None)
    _silence(proposal, f'component:{name}.amount')


def damages(case_id: str, proposal: dict) -> list[tuple[str, str, object]]:
    """(label, field the checker must refuse, how the record is damaged)."""
    record = proposal['opportunity']
    out = []
    for fact in proposal['facts']:
        key = f"{fact['subject']}.{fact['kind']}"
        if fact['kind'] == 'stage' and fact['readings']:
            wrong = 'eoi' if fact['readings'][0]['value'] != 'eoi' else 'admission'
            out.append(('wrong stage', key, lambda p, k=key, w=wrong: _restate(p, k, w)))
            break
    for fact in proposal['facts']:
        key = f"{fact['subject']}.{fact['kind']}"
        if fact['kind'] == 'deadline' and fact['readings']:
            out.append(('deadline called not stated', key, lambda p, k=key: _silence(p, k)))
            break
    for part in record['funding_components']:
        if part['amount']:
            out.append(('amount called not stated', f"component:{part['id']}.amount",
                        lambda p, n=part['id']: _drop_amount(p, n)))
            break
    rules = [r for r in record['eligibility_rules'] if r['evidence_refs']]
    if rules:
        name = rules[0]['id']
        out.append(('invented restriction', f'rule:{name}.eligibility_restriction',
                    lambda p, n=name, t=rules[0]['requirement']: _rule(p, n, t.rstrip('.') + ', and be under 30 years of age.')))
        last = [r for r in rules if r['blocking']][-1]
        out.append(('requirement reversed', f"rule:{last['id']}.eligibility_restriction",
                    lambda p, n=last['id'], t=last['requirement']: _rule(p, n, 'It is not necessary to meet this condition: ' + t)))
    if case_id != 'udem-exemption-doctoral':  # that award really is granted automatically
        out.append(('added guarantee', 'record.summary', lambda p: _summary(
            p, p['opportunity']['summary'], p['opportunity']['summary'] + ' Every eligible applicant is guaranteed the award.')))
    if case_id == 'usyd-rtp-stipend':
        out.append(('preference as requirement', 'rule:usyd-preference.eligibility_restriction', lambda p: _rule(
            p, 'usyd-preference', 'Applicants must be enrolled or intend to enrol in a PhD and must not have previously '
            'received an Australian Government or University scholarship for an HDR course.', blocking=True)))
        out.append(('full tuition overstated', 'record.summary', lambda p: _summary(p, 'for up to 14 research periods', 'for the whole degree, however long it takes')))
    if case_id == 'cgrs-d':
        out.append(('duration changed', 'record.summary', lambda p: _summary(
            p, p['opportunity']['summary'], p['opportunity']['summary'] + ' It is paid for five years.')))
    return out


def refused(answers: dict, key: str) -> bool:
    return (any(a['fact'] == key and a['result'] != 'supported' for a in answers['adjudications'])
            or any(o['fact'] == key and o['stated'] for o in answers['omissions']))


def run(checker_factory, out: Path, workers: int = 6) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    jobs = []
    for case in load_cases():
        reference = reference_proposal(case)
        if reference is None:
            continue
        snapshots = case_snapshots(case)
        jobs.append((case['id'], 'undamaged', None, reference, snapshots))
        for label, key, damage in damages(case['id'], reference):
            broken = copy.deepcopy(reference)
            damage(broken)
            jobs.append((case['id'], label, key, broken, snapshots))

    def one(job):
        case_id, label, key, proposal, snapshots = job
        checker = checker_factory()
        row = {'case': case_id, 'damage': label, 'field': key}
        try:
            candidate = extract_candidate(ExtractionProposal.model_validate(proposal), {s.id: s for s in snapshots})
            answers = checker({'task': 'check', 'candidate': candidate.model_dump(mode='json'),
                               'snapshots': [s.model_dump(mode='json') for s in snapshots]})
        except Exception as error:
            return {**row, 'error': f'{type(error).__name__}: {error}'[:300]}
        objections = ([{'fact': a['fact'], 'why': a['reason']} for a in answers['adjudications'] if a['result'] != 'supported']
                      + [{'fact': o['fact'], 'why': o['detail']} for o in answers['omissions'] if o['stated']])
        return {**row, 'caught': refused(answers, key) if key else None, 'objections': objections,
                'claims': len(answers['adjudications']), 'usage': checker.last_metadata.get('usage')}

    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(one, jobs))
    damaged = [r for r in rows if r['field'] and 'error' not in r]
    summary = {'model': checker_factory().model, 'damaged': len(damaged), 'caught': sum(r['caught'] for r in damaged),
               'missed': [f"{r['case']}: {r['damage']}" for r in damaged if not r['caught']],
               'objections_to_undamaged': {r['case']: r.get('objections') for r in rows if not r['field']},
               'errors': [r for r in rows if 'error' in r],
               'tokens': sum((r.get('usage') or {}).get('total_tokens', 0) for r in rows)}
    (out / 'rows.json').write_text(json.dumps(rows, indent=2, ensure_ascii=False) + '\n')
    (out / 'summary.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n')
    return summary


def main():
    from app.publication.model_pass import configured_pass
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if configured_pass('CHECK') is None:
        raise SystemExit('Set CHECK_MODEL and the key for its service first.')
    print(json.dumps(run(lambda: configured_pass('CHECK'), args.out), indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
