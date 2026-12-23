"""The model adapter: compact drafts in, checklists out, nothing trusted."""
import io
import json
from datetime import UTC, datetime
from email.message import Message
from urllib.error import HTTPError

import pytest

from app.publication.candidate import ExtractionProposal, extract_candidate
from app.publication.contracts import SourceSnapshot
from app.publication.draft import DraftRefused, plain_amount
from app.publication.model_pass import (
    DeepSeekPass, ModelNotConfigured, ModelPass, ModelQuotaExhausted, ModelUnavailable, check_connection, configured_pass,
    missing_configuration,
)

BODY = """Example Doctoral Award – program
Value
$40,000 per year for up to three years
Applications close 5 February 2027
You must be enrolled in a doctoral program.
Preference may be given to first-year students."""
SNAPSHOT = SourceSnapshot(id='snap-example', url='https://nserc-crsng.canada.ca/example', body=BODY,
                          retrieved_at=datetime(2026, 12, 1, tzinfo=UTC), parser_version='html-text/3')
URL = str(SNAPSHOT.url)
IDENTITY = {'id': 'example-award', 'scheme_name': 'Example Doctoral Award', 'funder': 'Example council',
            'destinations': ['CA'], 'links': {'summary_url': URL, 'requirements_url': URL, 'portal_url': URL}}


def stated(value, first, last=None):
    return {'value': value, 'first_line': first, 'last_line': last or first, 'not_stated_reason': None}


def silent(reason='The source does not say.'):
    return {'value': None, 'first_line': None, 'last_line': None, 'not_stated_reason': reason}


def draft(**changes):
    return {**{
        'award_described': True,
        'summary': stated('A doctoral award of $40,000 per year for up to three years.', 0, 2),
        'programmes': [{'id': 'doctoral', 'name': 'Doctoral study', 'degree_level': 'doctoral', 'institution': None,
                        'country': 'CA', 'duration_years': None, 'research_component': None, 'first_line': 0, 'last_line': 0}],
        'funding': [{'id': 'award', 'kind': 'other', 'status': 'specified', 'description': stated('$40,000 per year.', 2),
                     'conditions': stated('Paid for up to three years.', 2), 'amount': stated('$40,000', 2), 'currency': silent(),
                     'period': stated('per year', 2), 'rate_year': silent(), 'coverage': silent(),
                     'funding_relationship': stated('grant', 0)}],
        'rounds': [{'id': 'round-2027', 'label': stated('Applications', 3), 'intake': silent(), 'application_route': silent(),
                    'deadline': stated('5 February 2027', 3), 'stage': stated('scholarship', 3)}],
        'eligibility': [{'id': 'enrolled', 'requirement': 'Be enrolled in a doctoral program.', 'kind': 'enrolment_status',
                         'blocking': True, 'first_line': 4, 'last_line': 4}]}, **changes}


def reply(output, **extra):
    return json.dumps({'id': 'r1', 'model': 'm', 'status': 'completed', 'usage': {'total_tokens': 30}, 'output': [
        {'type': 'message', 'content': [{'type': 'output_text', 'text': json.dumps(output)}]}], **extra}).encode()


def adapter(output, seen=None):
    def transport(request, timeout):
        if seen is not None:
            seen.append(json.loads(request.data))
        return io.BytesIO(output if isinstance(output, bytes) else reply(output))
    return ModelPass('configured-model', 'test-key', transport=transport, sleep=lambda _: None)


def extract(output, seen=None, **payload):
    return adapter(output, seen)({'task': 'extract', 'snapshots': [SNAPSHOT.model_dump(mode='json')], 'identity': IDENTITY, **payload})


def test_the_request_is_stateless_strict_and_carries_numbered_lines():
    seen = []
    extract(draft(), seen)
    request = seen[0]
    assert request['store'] is False and 'tools' not in request and 'previous_response_id' not in request
    assert request['text']['format']['strict'] is True
    assert '2: $40,000 per year for up to three years' in request['input']
    assert 'Example Doctoral Award – program' in request['input']


def test_code_compiles_a_draft_into_a_consistent_proposal():
    raw = extract(draft())
    proposal = ExtractionProposal.model_validate(raw)
    candidate = extract_candidate(proposal, {SNAPSHOT.id: SNAPSHOT})
    assert candidate.missing_fact_keys == ()
    record = candidate.opportunity
    assert str(record.funding_components[0].amount) == '40000' and record.funding_components[0].currency is None
    cited = {r.evidence_id for f in candidate.facts.stated for r in f.readings}
    assert cited == {e.id for e in record.evidence}
    assert all(e.passage in BODY for e in record.evidence)
    assert record.eligibility_rules[0].evidence_refs


def test_a_compiled_draft_passes_the_code_gate():
    from app.publication.self_check import mechanical
    assert mechanical(extract(draft()), [SNAPSHOT])['ok']


@pytest.mark.parametrize('change,problem', [
    ({'award_described': False}, 'does not describe the named award'),
    ({'summary': stated('Text', 99)}, 'do not exist'),
    ({'summary': {**stated('Text', 0), 'first_line': None}}, 'without the source lines'),
    ({'eligibility': []}, 'record the stated requirements'),
    ({'funding': [{**draft()['funding'][0], 'amount': stated('10%', 2)}]}, 'not one sum of money'),
    ({'rounds': [{**draft()['rounds'][0], 'application_route': stated('x' * 201, 3)}]}, 'at most 200'),
])
def test_an_unusable_draft_is_refused_with_its_reasons(change, problem):
    with pytest.raises(DraftRefused) as error:
        extract(draft(**change))
    assert any(problem in p for p in error.value.problems)


@pytest.mark.parametrize('text,value', [('$40,000', '40000'), ('534,84 $', '534.84'), ('24 067,80', '24067.80'),
                                        ('CAD 1,500', '1500'), ('10%', None), ('$175 - $16,000', None)])
def test_amounts_are_read_as_printed(text, value):
    assert plain_amount(text) == value


def test_a_retry_sends_the_draft_and_its_problems():
    from app.publication.self_check import SelfCorrecting
    seen, outputs = [], [draft(summary=stated('Text', 99)), draft()]
    def transport(request, timeout):
        seen.append(json.loads(request.data))
        return io.BytesIO(reply(outputs[len(seen) - 1]))
    passing = SelfCorrecting(ModelPass('m', 'k', transport=transport))
    passing({'task': 'extract', 'snapshots': [SNAPSHOT.model_dump(mode='json')], 'identity': IDENTITY})
    second = json.loads(seen[1]['input'].split('\n', 1)[1])
    assert any('do not exist' in p for p in second['problems']) and second['previous_attempt']['summary']['first_line'] == 99
    assert passing.last_metadata['attempts'] == 2


def check(mutate=None):
    candidate = extract_candidate(ExtractionProposal.model_validate(extract(draft())), {SNAPSHOT.id: SNAPSHOT}).model_dump(mode='json')
    seen = []
    from app.publication.checklist import build_checklist
    body, claims, silences = build_checklist(candidate, [SNAPSHOT])
    answers = {'claims': [{'claim_id': k, 'lines_say': 'the claim', 'difference': None, 'about_this_award': True, 'result': 'supported'} for k in claims],
               'silences': [{'question_id': k, 'stated_in_source': False, 'line': None, 'what_it_says': None} for k in silences], 'missing': []}
    if mutate:
        mutate(answers, claims, silences)
    return adapter(answers, seen)({'task': 'check', 'candidate': candidate, 'snapshots': [SNAPSHOT.model_dump(mode='json')]}), candidate


def decide(answers, candidate):
    from app.publication.candidate import ExtractedCandidate
    from app.publication.contracts import OmissionCheck
    from app.publication.evidence_check import Adjudication, check_candidate
    from app.publication.gates import evaluate
    from tests.publication_helpers import no_findings
    candidate = ExtractedCandidate.model_validate(candidate)
    report = check_candidate(candidate, [Adjudication.model_validate(a) for a in answers['adjudications']],
                             omissions=[OmissionCheck.model_validate(o) for o in answers['omissions']], checked_at=datetime(2026, 12, 2, tzinfo=UTC))
    return evaluate(candidate.opportunity, report, {SNAPSHOT.id: SNAPSHOT}, register=no_findings())


def test_full_support_and_confirmed_silence_publish():
    decision = decide(*check())
    assert decision.decision.value == 'publish', decision.reasons


def test_a_named_difference_overrides_a_supported_verdict():
    def doubt(answers, claims, silences):
        answers['claims'][0]['difference'] = 'The source says preference, not requirement.'
    answers, candidate = check(doubt)
    assert answers['adjudications'][0]['result'] == 'unclear'
    assert decide(answers, candidate).decision.value == 'hold'


def test_lines_about_another_award_are_not_support():
    def doubt(answers, claims, silences):
        answers['claims'][0]['about_this_award'] = False
    assert decide(*check(doubt)).decision.value == 'hold'


def test_a_value_wrongly_called_not_stated_is_held():
    def find(answers, claims, silences):
        answers['silences'][0].update(stated_in_source=True, line=2, what_it_says='Canadian dollars')
    decision = decide(*check(find))
    assert decision.decision.value == 'hold'
    assert any('marked not stated, but the source states it' in r for r in decision.reasons)


def test_a_material_omission_is_held():
    def find(answers, claims, silences):
        answers['missing'].append({'kind': 'eligibility', 'line': 5, 'detail': 'first-year students are preferred'})
    assert any('leaves out something material' in r for r in decide(*check(find)).reasons)


@pytest.mark.parametrize('part', ['claims', 'silences'])
def test_a_skipped_question_is_refused(part):
    with pytest.raises(ValueError, match='omitted'):
        check(lambda answers, claims, silences: answers[part].pop())


@pytest.mark.parametrize('payload', [
    {'status': 'incomplete'},
    {'status': 'completed', 'output': [{'type': 'message', 'content': [{'type': 'refusal', 'refusal': 'No'}]}]},
    {'status': 'completed', 'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': '{"publish":true}'}]}]},
])
def test_refusal_or_incomplete_output_cannot_produce_a_candidate(payload):
    with pytest.raises(ValueError):
        extract(json.dumps(payload).encode())


def failing(codes, body=b'{}'):
    calls, waits = [], []
    def transport(request, timeout):
        calls.append(1)
        if len(calls) <= len(codes):
            raise HTTPError('u', codes[len(calls) - 1], 'x', Message(), io.BytesIO(body))
        return io.BytesIO(reply(draft()))
    return ModelPass('m', 'k', transport=transport, sleep=waits.append), calls, waits


def run(passing):
    return passing({'task': 'extract', 'snapshots': [SNAPSHOT.model_dump(mode='json')], 'identity': IDENTITY})


def test_service_faults_are_retried_with_growing_waits():
    passing, calls, waits = failing([429, 503])
    run(passing)
    assert len(calls) == 3 and waits == sorted(waits) and waits[0] > 0


def test_retries_are_bounded_and_client_errors_are_not_retried():
    passing, calls, _ = failing([500] * 50)
    with pytest.raises(ModelUnavailable):
        run(passing)
    assert len(calls) == 7
    passing, calls, _ = failing([400] * 5)
    with pytest.raises(ModelUnavailable):
        run(passing)
    assert len(calls) == 1


def test_an_account_without_credit_stops_at_once():
    passing, calls, waits = failing([429] * 5, b'{"error": {"type": "insufficient_quota", "code": "credit_balance_exhausted"}}')
    with pytest.raises(ModelQuotaExhausted):
        run(passing)
    assert len(calls) == 1 and waits == []


def test_pipeline_retains_usage_even_when_extraction_fails(tmp_path):
    from app.publication.pipeline import validate
    class FailedPass:
        last_metadata = {'usage': {'input_tokens': 8, 'output_tokens': 3, 'total_tokens': 11}}
        def __call__(self, payload):
            raise ValueError('Invalid model output')
    audit = tmp_path / 'audit'
    with pytest.raises(ValueError, match='Invalid model output'):
        validate([], FailedPass(), lambda _: [], audit)
    usage = json.loads((audit / 'usage.json').read_text())
    assert usage['totals']['total_tokens'] == 11
    assert usage['passes']['extraction']['input_tokens'] == 8


# --------------------------------------------------------------------- DeepSeek
def chat(content, reason='stop'):
    text = content if isinstance(content, str) else json.dumps(content)
    return json.dumps({'id': 'c1', 'model': 'deepseek-v4-pro', 'choices': [
        {'index': 0, 'finish_reason': reason, 'message': {'role': 'assistant', 'reasoning_content': '...', 'content': text}}],
        'usage': {'prompt_tokens': 20, 'completion_tokens': 10, 'total_tokens': 30, 'prompt_cache_hit_tokens': 5}}).encode()


def deepseek(*replies):
    seen = []
    def transport(request, timeout):
        seen.append(request)
        answer = replies[min(len(seen), len(replies)) - 1]
        if isinstance(answer, int):
            raise HTTPError('u', answer, 'x', Message(), io.BytesIO(b'{}'))
        return io.BytesIO(answer)
    return DeepSeekPass('deepseek-v4-pro', 'test-key', transport=transport, sleep=lambda _: None), seen


def test_deepseek_gets_the_schema_in_its_instructions_and_compiles_the_same_record():
    passing, seen = deepseek(b'\n\n' + chat(draft()))
    assert run(passing) == extract(draft())
    assert seen[0].full_url == 'https://api.deepseek.com/chat/completions'
    assert seen[0].get_header('Authorization') == 'Bearer test-key'
    body = json.loads(seen[0].data)
    system, user = body['messages']
    assert body['response_format'] == {'type': 'json_object'} and 'tools' not in body
    assert 'JSON Schema' in system['content'] and '"award_described"' in system['content']
    assert '2: $40,000 per year for up to three years' in user['content'] and 'given to first-year students' not in system['content']
    assert passing.last_metadata['usage'] == {'input_tokens': 20, 'output_tokens': 10, 'total_tokens': 30, 'cached_tokens': 5}


def test_a_blank_deepseek_answer_is_asked_for_again_and_its_tokens_are_counted():
    passing, seen = deepseek(chat('   '), chat('not json'), chat(draft()))
    run(passing)
    assert len(seen) == 3 and passing.last_metadata['usage']['total_tokens'] == 90
    passing, seen = deepseek(chat('  '))
    with pytest.raises(ValueError, match='no usable JSON'):
        run(passing)
    assert len(seen) == 3


def test_deepseek_output_of_the_wrong_shape_is_refused():
    with pytest.raises(DraftRefused):
        run(deepseek(chat({'publish': True}))[0])


@pytest.mark.parametrize('answer,error,calls', [
    (402, ModelQuotaExhausted, 1), (401, ModelNotConfigured, 1), (422, ModelUnavailable, 1), (503, ModelUnavailable, 7),
    (chat(draft(), 'length'), ValueError, 1), (chat(draft(), 'content_filter'), ValueError, 1),
    (chat('', 'insufficient_system_resource'), ModelUnavailable, 1)])
def test_deepseek_faults_are_told_apart(answer, error, calls):
    passing, seen = deepseek(answer)
    with pytest.raises(error):
        run(passing)
    assert len(seen) == calls


def test_an_incomplete_deepseek_checklist_is_asked_for_again_without_changing_a_verdict():
    from app.publication.checklist import build_checklist
    candidate = extract_candidate(ExtractionProposal.model_validate(extract(draft())), {SNAPSHOT.id: SNAPSHOT}).model_dump(mode='json')
    _, claims, silences = build_checklist(candidate, [SNAPSHOT])
    full = {'claims': [{'claim_id': k, 'lines_say': 'x', 'difference': None, 'about_this_award': True, 'result': 'supported'} for k in claims],
            'silences': [{'question_id': k, 'stated_in_source': False, 'line': None, 'what_it_says': None} for k in silences], 'missing': []}
    full['claims'][0]['result'] = 'unsupported'
    task = {'task': 'check', 'candidate': candidate, 'snapshots': [SNAPSHOT.model_dump(mode='json')]}
    passing, seen = deepseek(chat({**full, 'claims': full['claims'][1:]}), chat({'claims': []}), chat(full))
    answers = passing(task)
    assert len(seen) == 3 and answers['adjudications'][0]['result'] == 'unsupported'
    assert 'exactly once' in json.loads(seen[1].data)['messages'][0]['content']
    passing, seen = deepseek(chat(full))
    passing(task)
    assert len(seen) == 1


def test_the_model_name_picks_the_service_and_its_own_key(monkeypatch):
    for name in ('EXTRACT_COMMAND', 'CHECK_COMMAND', 'DEEPSEEK_API_KEY', 'OPENAI_API_KEY', 'EXTRACT_EFFORT', 'CHECK_EFFORT'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('EXTRACT_MODEL', 'deepseek-v4-pro')
    monkeypatch.setenv('CHECK_MODEL', 'gpt-5.4')
    monkeypatch.setenv('OPENAI_API_KEY', 'openai-key')
    assert configured_pass('EXTRACT') is None and missing_configuration() == ['DEEPSEEK_API_KEY']
    monkeypatch.setenv('DEEPSEEK_API_KEY', ' deepseek-key ')
    assert missing_configuration() == []
    extractor, checker = configured_pass('EXTRACT'), configured_pass('CHECK')
    assert isinstance(extractor, DeepSeekPass) and extractor.api_key == 'deepseek-key'
    assert type(checker) is ModelPass and checker.api_key == 'openai-key'


def test_the_connection_check_reports_the_model_or_the_fault():
    assert check_connection(deepseek(chat({'ready': True}))[0]) == 'deepseek-v4-pro'
    with pytest.raises(ModelNotConfigured, match='DEEPSEEK_API_KEY'):
        check_connection(deepseek(401)[0])


# ------------------------------------------------------- amounts in tables
TABLE = """Example Doctoral Award
You must be enrolled in a doctoral program.
Valeur : recherche
Par crédit | Par année (3 trimestres)
353,69 $ | 15 916,05 $
Les montants ci-dessus sont en dollars canadiens.
Valeur : hors recherche
Par crédit | Par année (3 trimestres)
251,88 $ | 11 334,60 $
Année 2026-2027. Les montants ci-dessus sont en dollars canadiens."""


def table_problems(**fields):
    from app.publication.self_check import mechanical
    snapshot = SNAPSHOT.model_copy(update={'body': TABLE})
    fund = {**draft()['funding'][0], 'description': stated('A tuition exemption.', 0), 'conditions': silent(),
            'amount': stated('15 916,05', 4), 'currency': stated('CAD', 5), 'period': stated('Par année', 3), 'funding_relationship': stated('grant', 0), **fields}
    body = draft(summary=stated('A doctoral award.', 0), funding=[fund],
                 eligibility=[{**draft()['eligibility'][0], 'first_line': 1, 'last_line': 1}],
                 rounds=[{**draft()['rounds'][0], 'label': stated('Automatic', 0), 'deadline': silent(), 'stage': silent()}])
    raw = adapter(body)({'task': 'extract', 'snapshots': [snapshot.model_dump(mode='json')], 'identity': IDENTITY})
    result = mechanical(raw, [snapshot])
    return result.get('defects', result['reasons'])


def test_a_table_gives_its_amounts_their_own_header_and_the_note_that_touches_it():
    assert table_problems() == []


@pytest.mark.parametrize('fields', [
    {'period': stated('Par crédit', 3)},          # the other column's header
    {'rate_year': stated('2026-2027', 9)},        # the other table's note
    {'currency': stated('CAD', 9)},               # the other table's note
])
def test_a_value_from_another_column_or_table_is_not_attached(fields, monkeypatch):
    monkeypatch.setattr('app.publication.draft.tidy', lambda draft, lines: draft)  # the gate alone
    assert any('not associated' in p for p in table_problems(**fields))


def test_a_statement_about_all_amounts_covers_every_table():
    global TABLE
    before = TABLE
    try:
        TABLE = before.replace('You must be', 'Tarification 2026-2027. Tous les montants indiqués sont en dollars canadiens. You must be')
        assert table_problems(currency=stated('CAD', 1), rate_year=stated('2026-2027', 1)) == []
    finally:
        TABLE = before


def test_a_figure_that_prices_another_benefit_is_not_demanded_for_this_one():
    from app.publication.self_check import mechanical
    main = draft()['funding'][0]
    extra = {**main, 'id': 'relocation', 'description': stated('Relocation help.', 2), 'amount': silent(), 'period': silent(), 'conditions': silent()}
    both = mechanical(extract(draft(funding=[main, extra])), [SNAPSHOT])
    alone = mechanical(extract(draft(funding=[extra])), [SNAPSHOT])
    assert both['ok'], both
    assert any('gives one figure' in r for r in alone['reasons'])
