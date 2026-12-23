"""Stateless model adapters for the two passes: DeepSeek and OpenAI.

The model name picks the service: ``deepseek-*`` uses DeepSeek's Chat
Completions API with ``DEEPSEEK_API_KEY``, anything else OpenAI's Responses API
with ``OPENAI_API_KEY``. The two passes may use different services.

The extraction pass writes a compact draft that code compiles (``draft.py``);
the checking pass answers a checklist that code turns into verdicts
(``checklist.py``). OpenAI enforces the answer's schema; DeepSeek only promises
valid JSON, so its schema goes in the instructions. Both results are validated
locally, and an unreadable or incomplete answer is asked for again. No conversation state, tools, source instructions or
model confidence can publish.
"""
import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from pydantic import ValidationError

from app.domain.models import VARIES
from app.publication.checklist import (
    CHECK_INSTRUCTIONS, CheckerAnswers, build_checklist, read_answers,
)
from app.publication.contracts import SourceSnapshot
from app.publication.draft import (
    EXTRACT_INSTRUCTIONS, REPAIR_INSTRUCTIONS, Draft, DraftPatch, DraftRefused, apply_patch, compile_draft, source_view,
)
from app.publication.second_reading import READ_INSTRUCTIONS, Reading

MAX_OUTPUT_TOKENS = 32_000
MAX_RESPONSE_BYTES = 4_000_000
SEVERAL_COUNTRIES = (
    f'This award may be studied in more than one country. Give one programme per degree level, not one per country, with country '
    f'"{VARIES}" when the lines you cite say that it is studied in several countries, or that the country depends on the programme, '
    'university or applicant. If the source shows a single country of study, give that country instead. The citizenship or home '
    'country of applicants is not a country of study.')
CALL_ATTEMPTS = 7
REPLY_ATTEMPTS = 3  # for an answer that is not usable JSON or skips a question
RETRY_STATUSES = frozenset({408, 409, 429, 500, 502, 503, 504})
_STRICT_DROP_KEYS = {
    'default', 'exclusiveMinimum', 'exclusiveMaximum', 'format',
    'maximum', 'maxItems', 'maxLength', 'minimum', 'minItems', 'minLength',
    'title', 'uniqueItems',
}


class ModelUnavailable(Exception):
    """The model service failed; says nothing about the source or the record."""


class ModelQuotaExhausted(ModelUnavailable):
    """The account has no credit left: only an operator can fix it, so nothing retries."""


class ModelNotConfigured(ModelUnavailable):
    """The service refused the key: only an operator can fix it, so nothing retries."""


class UnusableReply(ValueError):
    """The service answered, but not with a complete JSON object."""


def _out_of_credit(error: HTTPError) -> bool:
    if error.code == 402:
        return True
    if error.code != 429:
        return False
    try:
        detail = json.loads(error.read(20_000)).get('error') or {}
    except (OSError, ValueError, AttributeError):
        return False
    return 'insufficient_quota' in (detail.get('type'), detail.get('code'))


def _strictify(node, drop=frozenset(_STRICT_DROP_KEYS)):
    if isinstance(node, list):
        return [_strictify(item, drop) for item in node]
    if not isinstance(node, dict):
        return node
    if '$ref' in node:
        return {'$ref': node['$ref']}
    out = {}
    for key, value in node.items():
        if key in ('properties', '$defs') and isinstance(value, dict):
            out[key] = {name: _strictify(item, drop) for name, item in value.items()}
        elif key not in drop:
            out[key] = _strictify(value, drop)
    if out.get('type') == 'object' and 'properties' in out:
        out['additionalProperties'] = False
        out['required'] = list(out['properties'])
    return out


class ModelPass:
    url = 'https://api.openai.com/v1/responses'
    key_name = 'OPENAI_API_KEY'

    def __init__(self, model: str, api_key: str, *, effort: str | None = None,
                 transport=urlopen, sleep=time.sleep):
        if not model or not api_key:
            raise ValueError('Explicit model and API key configuration is required')
        self.model, self.api_key, self.effort = model, api_key, effort
        self.transport, self.sleep = transport, sleep
        self.last_metadata: dict = {}
        self.last_draft: dict | None = None

    def __call__(self, payload: dict) -> object:
        self.last_metadata, self.last_draft = {}, None
        snapshots = [SourceSnapshot.model_validate(s) for s in payload['snapshots']]
        if payload.get('task') == 'extract':
            return self._extract(payload, snapshots)
        if payload.get('task') == 'check':
            return self._check(payload, snapshots)
        if payload.get('task') == 'read':
            return self._read(payload, snapshots)
        raise ValueError('Unknown model task')

    def _extract(self, payload: dict, snapshots: list[SourceSnapshot]) -> dict:
        identity = payload.get('identity')
        if not identity:
            raise ValueError('Extraction needs the registered identity of the award')
        body = {'award': {'name': identity['scheme_name'], 'provider': identity['funder'],
                          'exact_target': payload.get('target_award')},
                'study_levels': payload.get('study_levels') or 'every level the award funds',
                'source': source_view(snapshots)}
        if len(identity['destinations']) > 1 or VARIES in identity['destinations']:
            body['destination_note'] = SEVERAL_COUNTRIES
        previous = payload.get('previous_record')
        if previous:
            body['previous_record'] = {k: v for k, v in previous.items() if k != 'evidence'}
        earlier = payload.get('previous_attempt')
        if payload.get('problems') and _is_draft(earlier):
            # Small answer, and the same opening as the first request, so the service can reuse it.
            body.update(previous_attempt=earlier, problems=payload['problems'], instructions=REPAIR_INSTRUCTIONS)
            changes = self._call('scholarcheck_repair', EXTRACT_INSTRUCTIONS, body, DraftPatch.model_json_schema())
            try:
                raw = changes if _is_draft(changes) else apply_patch(earlier, DraftPatch.model_validate(changes))
            except ValidationError as error:
                self.last_draft = earlier
                raise DraftRefused([f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()]) from error
        else:
            if payload.get('problems'):
                body.update(previous_attempt=earlier, problems=payload['problems'],
                            instructions='previous_attempt was refused for the reasons in `problems`. Return a complete corrected draft.')
            raw = self._call('scholarcheck_draft', EXTRACT_INSTRUCTIONS, body, Draft.model_json_schema())
        self.last_draft = raw
        try:
            draft = Draft.model_validate(raw)
        except ValidationError as error:
            raise DraftRefused([f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()]) from error
        return compile_draft(draft, snapshots, identity)

    def _check(self, payload: dict, snapshots: list[SourceSnapshot]) -> dict:
        body, claims, silences = build_checklist(payload['candidate'], snapshots, payload.get('settled'))
        instructions = CHECK_INSTRUCTIONS
        for attempt in range(1, REPLY_ATTEMPTS + 1):
            raw = self._call('scholarcheck_check', instructions, body, CheckerAnswers.model_json_schema())
            try:
                return read_answers(CheckerAnswers.model_validate(raw), payload['candidate'], snapshots, claims, silences, payload.get('settled'))
            except ValueError as error:
                # Only the form is asked for again, never a different verdict.
                if attempt == REPLY_ATTEMPTS:
                    raise
                instructions = CHECK_INSTRUCTIONS + (
                    '\nAn earlier answer was incomplete or did not follow the schema. Answer every claim_id and question_id '
                    'exactly once, with every field. The problem was: ' + _form_problem(error))
        raise AssertionError('unreachable')

    def _read(self, payload: dict, snapshots: list[SourceSnapshot]) -> dict:
        # The record is never part of this request; that is what makes the reading independent.
        award = payload['award']
        body = {'award': {'name': award['scheme_name'], 'provider' if not payload.get('listed') else 'listed_on_the_site_of': award['funder'], 'exact_target': payload.get('target_award')},
                'source': source_view(snapshots)}
        for attempt in range(1, REPLY_ATTEMPTS + 1):
            raw = self._call('scholarcheck_read', READ_INSTRUCTIONS, body, Reading.model_json_schema())
            try:
                return Reading.model_validate(raw).model_dump(mode='json')
            except ValidationError:
                if attempt == REPLY_ATTEMPTS:
                    raise
        raise AssertionError('unreachable')

    def _call(self, name: str, instructions: str, body: dict, schema: dict) -> dict:
        text = 'Task data as JSON:\n' + json.dumps(body, ensure_ascii=False, separators=(',', ':'))
        data = json.dumps(self._request(name, instructions, text, schema), ensure_ascii=False).encode()
        for attempt in range(1, REPLY_ATTEMPTS + 1):
            raw = self._send(data)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise ValueError('Model response exceeded audit size limit')
            try:
                result = json.loads(raw)
                self._record(result)
                parsed = json.loads(self._text(result))
                if not isinstance(parsed, dict):
                    raise UnusableReply('Model output must be one JSON object')
                return parsed
            except (json.JSONDecodeError, UnusableReply) as error:
                if attempt == REPLY_ATTEMPTS:
                    raise UnusableReply(f'Model gave no usable JSON in {attempt} replies') from error
        raise AssertionError('unreachable')

    def _request(self, name: str, instructions: str, text: str, schema: dict) -> dict:
        request = {
            'model': self.model, 'instructions': instructions, 'input': text,
            'store': False, 'max_output_tokens': MAX_OUTPUT_TOKENS,
            'text': {'format': {'type': 'json_schema', 'name': name, 'strict': True, 'schema': _strictify(schema)}}}
        if self.effort:
            request['reasoning'] = {'effort': self.effort}
        return request

    def _text(self, result: dict) -> str:
        if result.get('status') != 'completed':
            raise ValueError('Model response did not complete')
        content = [part for item in result.get('output', []) if item.get('type') == 'message'
                   for part in item.get('content', [])]
        if any(part.get('type') == 'refusal' for part in content):
            raise ValueError('Model declined the task')
        return ''.join(p['text'] for p in content if p.get('type') == 'output_text')

    def _usage(self, result: dict) -> dict | None:
        return result.get('usage')

    def _record(self, result: dict) -> None:
        """Keep what was used, summed over every reply this pass paid for."""
        spent, usage = self.last_metadata.get('usage') or {}, self._usage(result)
        if usage:
            usage = {**usage, **{k: spent.get(k, 0) + usage.get(k, 0) for k in ('input_tokens', 'output_tokens', 'total_tokens')}}
        self.last_metadata = {'id': result.get('id'), 'model': result.get('model'), 'status': result.get('status'),
                              'usage': usage or spent or None, 'replies': self.last_metadata.get('replies', 0) + 1}

    def _send(self, data: bytes) -> bytes:
        """Bounded retries for faults of the service, never for its answers."""
        for attempt in range(1, CALL_ATTEMPTS + 1):
            request = Request(self.url, data=data, headers={
                'Authorization': 'Bearer ' + self.api_key, 'Content-Type': 'application/json'})
            try:
                with self.transport(request, timeout=300) as response:
                    return response.read(MAX_RESPONSE_BYTES + 1)
            except HTTPError as error:
                if error.code == 401:
                    raise ModelNotConfigured(f'the model service refused the key; check {self.key_name}') from None
                if _out_of_credit(error):
                    raise ModelQuotaExhausted('the model account has no credit left; add credit, then retry') from None
                if error.code not in RETRY_STATUSES or attempt == CALL_ATTEMPTS:
                    raise ModelUnavailable(f'model service answered {error.code}') from None
                wait = _retry_after(error) or 2 ** attempt * 2
            except (URLError, OSError) as error:
                if attempt == CALL_ATTEMPTS:
                    raise ModelUnavailable(f'model service unreachable ({type(error).__name__})') from None
                wait = 2 ** attempt * 2
            self.sleep(min(wait, 60))
        raise AssertionError('unreachable')


class DeepSeekPass(ModelPass):
    """https://api-docs.deepseek.com/api/create-chat-completion"""

    url = 'https://api.deepseek.com/chat/completions'
    key_name = 'DEEPSEEK_API_KEY'
    # Thinking counts towards the limit, so it is higher than OpenAI's.
    max_tokens = 64_000

    def _request(self, name: str, instructions: str, text: str, schema: dict) -> dict:
        shape = json.dumps(_strictify(schema, frozenset({'title', 'default'})), ensure_ascii=False, separators=(',', ':'))
        return {
            'model': self.model, 'max_tokens': self.max_tokens, 'stream': False,
            'reasoning_effort': self.effort or 'high', 'response_format': {'type': 'json_object'},
            'messages': [
                {'role': 'system', 'content': instructions + (
                    '\n\nAnswer with one JSON object and nothing else. It must be an instance of this JSON Schema: include every '
                    'property, use null where a value is absent, add no other property, and do not repeat the schema.\n' + shape)},
                {'role': 'user', 'content': text}]}

    def _text(self, result: dict) -> str:
        choice = (result.get('choices') or [{}])[0]
        reason = choice.get('finish_reason')
        if reason == 'insufficient_system_resource':
            raise ModelUnavailable('model service ran out of capacity')
        if reason == 'content_filter':
            raise ValueError('Model declined the task')
        if reason != 'stop':
            raise ValueError('Model response did not complete')
        return (choice.get('message') or {}).get('content') or ''

    def _usage(self, result: dict) -> dict | None:
        usage = result.get('usage')
        return usage and {'input_tokens': usage.get('prompt_tokens', 0), 'output_tokens': usage.get('completion_tokens', 0),
                          'total_tokens': usage.get('total_tokens', 0), 'cached_tokens': usage.get('prompt_cache_hit_tokens', 0)}


def _is_draft(value: object) -> bool:
    try:
        Draft.model_validate(value)
        return True
    except ValidationError:
        return False


def _form_problem(error: ValueError) -> str:
    if isinstance(error, ValidationError):
        return '; '.join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()[:8])
    return str(error)


def _retry_after(error: HTTPError) -> float | None:
    try:
        return float(error.headers.get('Retry-After')) if error.headers else None
    except (TypeError, ValueError):
        return None


def _service(model: str) -> type[ModelPass]:
    return DeepSeekPass if model.startswith('deepseek') else ModelPass


def configured_pass(stage):
    # Import lazily to avoid a cycle with the CLI's command adapter.
    from app.publication.pipeline import command_pass
    command = os.getenv(stage + '_COMMAND')
    if command:
        return command_pass(command)
    model = os.getenv(stage + '_MODEL')
    if not model:
        return None
    service = _service(model)
    key = (os.getenv(service.key_name) or '').strip()
    return service(model, key, effort=os.getenv(stage + '_EFFORT') or None) if key else None


def missing_configuration() -> list[str]:
    """What an operator still has to set, by variable name; never a value."""
    missing = []
    for stage in ('EXTRACT', 'CHECK'):
        if configured_pass(stage) is None:
            model = os.getenv(stage + '_MODEL')
            missing.append(_service(model).key_name if model else stage + '_MODEL')
    return list(dict.fromkeys(missing))


def check_connection(passing: ModelPass) -> str:
    """One tiny request: proves the key, the credit and the model name."""
    answer = passing._call('connection_check', 'Set ready to true.', {'question': 'Are you ready?'},
                           {'type': 'object', 'properties': {'ready': {'type': 'boolean'}}})
    if answer.get('ready') is not True:
        raise UnusableReply('Model did not follow the requested form')
    return passing.last_metadata.get('model') or passing.model


__all__ = ['DeepSeekPass', 'ModelNotConfigured', 'ModelPass', 'ModelQuotaExhausted', 'ModelUnavailable', 'UnusableReply',
           'check_connection', 'configured_pass', 'missing_configuration']
