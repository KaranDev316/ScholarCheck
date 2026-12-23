"""The benchmark harness classifies runs by the stage they reach, without model calls."""
import copy

import pytest

from app.evaluation import harness

pytestmark = pytest.mark.skipif(not (harness.EVIDENCE / 'publication').exists(), reason='needs the retained pages in var/evidence, which are not in the repository')
CASES = {case['id']: case for case in harness.load_cases()}


def supported_checker(payload):
    """A checker that supports every stated reading, with consistent applicability."""
    candidate = payload['candidate']
    record = candidate['opportunity']
    facts = candidate['facts']['facts']
    years = {f['subject']: f['value'] for f in facts if f['kind'] == 'rate_year' and f['state'] == 'stated'}
    routes = {f"round:{r['id']}": r.get('route') for r in record.get('rounds', [])}
    verdicts = []
    for fact in facts:
        if fact['state'] != 'stated':
            continue
        subject = fact['subject']
        rounds = [subject.split(':', 1)[1]] if subject.startswith('round:') else []
        for reading in fact['readings']:
            verdicts.append({
                'fact': f"{subject}.{fact['kind']}", 'snapshot_id': reading['snapshot_id'],
                'evidence_id': reading['evidence_id'], 'excerpt': reading['excerpt'], 'result': 'supported',
                'applies_to': {'scholarship': record['scheme_name'], 'rounds': rounds,
                               'rate_year': years.get(subject), 'application_route': routes.get(subject),
                               'note': 'test'}})
    omissions = [{'fact': f"{f['subject']}.{f['kind']}", 'stated': False} for f in facts if f['state'] == 'unspecified']
    return {'adjudications': verdicts, 'omissions': omissions}


def reference_extractor(case_id):
    reference = harness.reference_proposal(CASES[case_id])
    return lambda payload: copy.deepcopy(reference)


def test_every_publish_case_has_a_reference_that_passes_mechanically():
    for case in CASES.values():
        if case['expected'] != 'publish':
            continue
        reference = harness.reference_proposal(case)
        assert reference is not None, case['id']
        assert harness.mechanical(reference, harness.case_snapshots(case))['ok'], case['id']


def test_a_correct_extraction_with_full_support_is_counted_as_an_unassisted_publish(tmp_path):
    result = harness.run_case(CASES['udem-exemption-doctoral'], reference_extractor('udem-exemption-doctoral'),
                              supported_checker, tmp_path / 'run')
    assert result['stage'] == 'decided'
    assert result['decision'] == 'publish'
    assert result['correct']
    assert result['mechanical']['ok']
    assert result['score']['recall'] == 1.0


def test_an_extraction_that_breaks_the_schema_stops_at_proposal_schema(tmp_path):
    result = harness.run_case(CASES['cgrs-d'], lambda payload: {'opportunity': {}}, supported_checker,
                              tmp_path / 'run')
    assert result['stage'] == 'proposal_schema'
    assert not result['correct']
    assert result['error'].startswith('ValidationError')
    assert result['mechanical']['stage'] == 'proposal_schema'


def test_a_quote_that_does_not_state_its_value_stops_at_candidate(tmp_path):
    broken = harness.reference_proposal(CASES['usyd-rtp-stipend'])
    for fact in broken['facts']:
        if fact['kind'] == 'amount' and fact['readings']:
            fact['readings'][0]['value'] = '99999'
    result = harness.run_case(CASES['usyd-rtp-stipend'], lambda payload: copy.deepcopy(broken),
                              supported_checker, tmp_path / 'run')
    assert result['stage'] == 'candidate'
    assert 'ExtractionRefused' in result['error']
    assert result['score']['recall'] < 1.0
    assert 'amount=44293' in result['score']['missing']


def test_a_failing_checker_call_is_its_own_stage(tmp_path):
    def broken_checker(payload):
        raise TimeoutError('provider timed out')
    result = harness.run_case(CASES['cgrs-d'], reference_extractor('cgrs-d'), broken_checker, tmp_path / 'run')
    assert result['stage'] == 'checker_call'
    assert result['mechanical']['ok']


def test_an_unsupported_verdict_is_a_decided_hold(tmp_path):
    def doubting_checker(payload):
        answers = supported_checker(payload)
        answers['adjudications'][0].update(result='unclear', reason='test', applies_to=None)
        return answers
    result = harness.run_case(CASES['cgrs-d'], reference_extractor('cgrs-d'), doubting_checker, tmp_path / 'run')
    assert result['stage'] == 'decided'
    assert result['decision'] == 'hold'
    assert not result['correct']


def test_summary_separates_publish_rate_from_holds():
    rows = [
        {'case': 'a', 'expected': 'publish', 'stage': 'decided', 'decision': 'publish', 'correct': True,
         'error': None, 'reasons': [], 'mechanical': {'ok': True}, 'score': {'recall': 1.0}, 'tokens': 100},
        {'case': 'a', 'expected': 'publish', 'stage': 'candidate', 'decision': None, 'correct': False,
         'error': 'ExtractionRefused: x', 'reasons': [], 'mechanical': {'ok': False}, 'score': {'recall': 0.5}, 'tokens': None},
        {'case': 'b', 'expected': 'hold', 'stage': 'decided', 'decision': 'hold', 'correct': True,
         'error': None, 'reasons': ['r'], 'mechanical': None, 'score': None, 'tokens': 300},
    ]
    summary = harness.summarise(rows)
    assert summary['unassisted_publish_rate'] == 0.5
    assert summary['correct_hold_rate'] == 1.0
    assert summary['mechanical_pass_rate'] == 0.5
    assert summary['mean_value_recall'] == 0.75
    assert summary['mean_tokens'] == 200
    assert summary['funnel']['candidate'] == 1
    assert summary['top_failures'] == [('ExtractionRefused: x', 1)]
    assert '| unassisted publish rate | 0.5 |' in harness.markdown(summary, 't')


def _broken_reference():
    broken = harness.reference_proposal(CASES['usyd-rtp-stipend'])
    amount = next(f for f in broken['facts'] if f['kind'] == 'amount' and f['readings'])
    amount['readings'][0]['value'] = '99999'
    broken['facts'] = [f for f in broken['facts'] if f['kind'] != 'summary']
    return broken


def test_self_correction_lists_every_problem_and_retries_once(tmp_path):
    calls = []

    def extractor(payload):
        calls.append(payload)
        return _broken_reference() if len(calls) == 1 else harness.reference_proposal(CASES['usyd-rtp-stipend'])

    result = harness.run_case(CASES['usyd-rtp-stipend'], harness.SelfCorrecting(extractor), supported_checker,
                              tmp_path / 'run')
    assert result['decision'] == 'publish' and result['attempts'] == 2
    assert 'problems' not in calls[0]
    assert any('99999' in p for p in calls[1]['problems'])
    assert any(p.startswith('record.summary') for p in calls[1]['problems'])
    assert harness.summarise([result])['first_try_publish_rate'] == 0


def test_self_correction_stops_after_its_retry_and_never_hides_the_failure(tmp_path):
    result = harness.run_case(CASES['usyd-rtp-stipend'], harness.SelfCorrecting(lambda _: _broken_reference()),
                              supported_checker, tmp_path / 'run')
    assert result['stage'] == 'candidate' and result['attempts'] == 2


def test_a_good_first_attempt_is_not_retried(tmp_path):
    result = harness.run_case(CASES['cgrs-d'], harness.SelfCorrecting(reference_extractor('cgrs-d')),
                              supported_checker, tmp_path / 'run')
    assert result['decision'] == 'publish' and result['attempts'] == 1


@pytest.mark.parametrize('case_id', sorted(CASES))
def test_both_renderings_cover_the_same_pages(case_id):
    old = harness.case_snapshots(CASES[case_id], 'html-text/1')
    new = harness.case_snapshots(CASES[case_id], 'html-text/2')
    assert [s.url for s in old] == [s.url for s in new]
    assert {s.parser_version for s in old} == {'html-text/1'}
    assert {s.parser_version for s in new} == {'html-text/2'}


def test_every_reference_is_on_target_and_a_bachelor_award_is_not():
    for case in CASES.values():
        reference = harness.reference_proposal(case)
        if reference:
            assert harness.on_target(reference, case) is True, case['id']
    wrong = harness.reference_proposal(CASES['udem-exemption-doctoral'])
    wrong['opportunity']['programmes'][0]['degree_level'] = 'bachelor'
    assert harness.on_target(wrong, CASES['udem-exemption-doctoral']) is False


def test_the_target_reaches_only_the_extractor_and_a_wrong_award_is_not_a_pass(tmp_path):
    case = {**CASES['cgrs-d'], 'target': {'award': 'Another award', 'scheme_terms': ['another'], 'degree_levels': ['doctoral']}}
    seen = {}

    def extractor(payload):
        seen['extract'] = payload.get('target_award')
        return harness.reference_proposal(case)

    def checker(payload):
        seen['check'] = 'target_award' in payload
        return supported_checker(payload)

    result = harness.run_case(case, extractor, checker, tmp_path / 'run', targeted=True)
    assert seen == {'extract': 'Another award', 'check': False}
    assert result['decision'] == 'publish' and result['on_target'] is False and not result['correct']


def test_first_try_failures_survive_a_successful_retry_and_a_failed_one(tmp_path):
    calls = []

    def extractor(payload):
        calls.append(payload)
        if len(calls) == 1:
            return _broken_reference()
        if len(calls) == 4:
            raise TimeoutError('slow')
        return _broken_reference() if len(calls) == 3 else harness.reference_proposal(CASES['usyd-rtp-stipend'])

    good = harness.run_case(CASES['usyd-rtp-stipend'], harness.SelfCorrecting(extractor), supported_checker, tmp_path / 'a')
    assert [a['mechanical']['ok'] for a in good['by_attempt']] == [False, True]
    summary = harness.summarise([good])
    assert summary['first_try_mechanical_rate'] == 0 and summary['mechanical_pass_rate'] == 1
    assert summary['first_try_reasons'] and not summary['final_reasons']

    failed = harness.run_case(CASES['usyd-rtp-stipend'], harness.SelfCorrecting(extractor), supported_checker, tmp_path / 'b')
    assert failed['stage'] == 'candidate' and 'TimeoutError' in failed['retry_error']


def test_shape_counts_camel_case_model_output():
    raw = {'opportunity': {'eligibilityRules': [{}, {}], 'fundingComponents': [{}]}, 'facts': []}
    assert harness._shape(raw) == {'programmes': 0, 'rounds': 0, 'eligibility_rules': 2, 'funding_components': 1}
