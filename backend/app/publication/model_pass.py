"""Stateless OpenAI Responses API adapter for the two model passes.

The extraction pass writes a compact draft that code compiles (``draft.py``);
the checking pass answers a checklist that code turns into verdicts
(``checklist.py``). Both use strict structured output, and both results are
validated again locally. No conversation state, tools, source instructions or
model confidence can publish.
"""
import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from pydantic import ValidationError

from app.publication.checklist import (
    CHECK_INSTRUCTIONS, CheckerAnswers, build_checklist, read_answers,
)
from app.publication.contracts import SourceSnapshot
from app.publication.draft import (
    EXTRACT_INSTRUCTIONS, Draft, DraftRefused, compile_draft, source_view,
)

MAX_OUTPUT_TOKENS = 32_000
MAX_RESPONSE_BYTES = 4_000_000
CALL_ATTEMPTS = 7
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


def _out_of_credit(error: HTTPError) -> bool:
    try:
        detail = json.loads(error.read(20_000)).get('error') or {}
    except (OSError, ValueError, AttributeError):
        return False
    return 'insufficient_quota' in (detail.get('type'), detail.get('code'))


def _strictify(node):
    if isinstance(node, list):
        return [_strictify(item) for item in node]
    if not isinstance(node, dict):
        return node
    if '$ref' in node:
        return {'$ref': node['$ref']}
    out = {}
    for key, value in node.items():
        if key in ('properties', '$defs') and isinstance(value, dict):
            out[key] = {name: _strictify(item) for name, item in value.items()}
        elif key not in _STRICT_DROP_KEYS:
            out[key] = _strictify(value)
    if out.get('type') == 'object' and 'properties' in out:
        out['additionalProperties'] = False
        out['required'] = list(out['properties'])
    return out


class ModelPass:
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
        raise ValueError('Unknown model task')

    def _extract(self, payload: dict, snapshots: list[SourceSnapshot]) -> dict:
        identity = payload.get('identity')
        if not identity:
            raise ValueError('Extraction needs the registered identity of the award')
        body = {'award': {'name': identity['scheme_name'], 'provider': identity['funder'],
                          'exact_target': payload.get('target_award')},
                'study_levels': payload.get('study_levels') or 'every level the award funds',
                'source': source_view(snapshots)}
        previous = payload.get('previous_record')
        if previous:
            body['previous_record'] = {k: v for k, v in previous.items() if k != 'evidence'}
        instructions = EXTRACT_INSTRUCTIONS
        if payload.get('problems'):
            body['previous_attempt'] = payload.get('previous_attempt')
            body['problems'] = payload['problems']
            instructions += ('\nprevious_attempt was refused for the reasons in `problems`. Return a complete corrected draft: '
                             'fix every problem from the source, keep what was right, and mark a value not stated only when the source is silent.')
        raw = self._call('scholarcheck_draft', instructions, body, Draft.model_json_schema())
        self.last_draft = raw
        try:
            draft = Draft.model_validate(raw)
        except ValidationError as error:
            raise DraftRefused([f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()]) from error
        return compile_draft(draft, snapshots, identity)

    def _check(self, payload: dict, snapshots: list[SourceSnapshot]) -> dict:
        body, claims, silences = build_checklist(payload['candidate'], snapshots)
        raw = self._call('scholarcheck_check', CHECK_INSTRUCTIONS, body, CheckerAnswers.model_json_schema())
        return read_answers(CheckerAnswers.model_validate(raw), payload['candidate'], snapshots, claims, silences)

    def _call(self, name: str, instructions: str, body: dict, schema: dict) -> dict:
        request_body = {
            'model': self.model, 'instructions': instructions,
            'input': 'Task data as JSON:\n' + json.dumps(body, ensure_ascii=False, separators=(',', ':')),
            'store': False, 'max_output_tokens': MAX_OUTPUT_TOKENS,
            'text': {'format': {'type': 'json_schema', 'name': name, 'strict': True, 'schema': _strictify(schema)}}}
        if self.effort:
            request_body['reasoning'] = {'effort': self.effort}
        raw = self._send(json.dumps(request_body, ensure_ascii=False).encode())
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError('Model response exceeded audit size limit')
        result = json.loads(raw)
        self.last_metadata = {k: result.get(k) for k in ('id', 'model', 'status', 'usage')}
        if result.get('status') != 'completed':
            raise ValueError('Model response did not complete')
        content = [part for item in result.get('output', []) if item.get('type') == 'message'
                   for part in item.get('content', [])]
        if any(part.get('type') == 'refusal' for part in content):
            raise ValueError('Model declined the task')
        parsed = json.loads(''.join(p['text'] for p in content if p.get('type') == 'output_text'))
        if not isinstance(parsed, dict):
            raise ValueError('Model output must be one JSON object')
        return parsed

    def _send(self, data: bytes) -> bytes:
        """Bounded retries for faults of the service, never for its answers."""
        for attempt in range(1, CALL_ATTEMPTS + 1):
            request = Request('https://api.openai.com/v1/responses', data=data, headers={
                'Authorization': 'Bearer ' + self.api_key, 'Content-Type': 'application/json'})
            try:
                with self.transport(request, timeout=300) as response:
                    return response.read(MAX_RESPONSE_BYTES + 1)
            except HTTPError as error:
                if error.code == 429 and _out_of_credit(error):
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


def _retry_after(error: HTTPError) -> float | None:
    try:
        return float(error.headers.get('Retry-After')) if error.headers else None
    except (TypeError, ValueError):
        return None


def configured_pass(stage):
    # Import lazily to avoid a cycle with the CLI's command adapter.
    from app.publication.pipeline import command_pass
    command = os.getenv(stage + '_COMMAND')
    if command:
        return command_pass(command)
    model, key = os.getenv(stage + '_MODEL'), os.getenv('OPENAI_API_KEY')
    return ModelPass(model, key, effort=os.getenv(stage + '_EFFORT') or None) if model and key else None


__all__ = ['ModelPass', 'ModelQuotaExhausted', 'ModelUnavailable', 'configured_pass']
