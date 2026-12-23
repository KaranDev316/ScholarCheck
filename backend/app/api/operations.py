"""Operator view of the pipeline: what failed, why, and what to do next.

Closed unless ``OPERATOR_TOKEN`` is configured, and every request must carry it.
Unlike the public API these answers include reasons, evidence quotes and
proposals. The two actions only ask for another attempt; nothing here publishes.
"""
import hmac
import threading
import time
from collections import deque

import psycopg
from fastapi import APIRouter, Depends, Query, Request

from app.api.errors import ApiError, ErrorCode
from app.api.opportunities import connect, unavailable
from app.monitoring.worker import STALE_AFTER
from app.operations.actions import recheck_record, retry_candidate
from app.operations.metrics import pipeline_metrics

MIN_TOKEN_LENGTH = 24
FAILURE_LIMIT, FAILURE_WINDOW = 10, 60.0


class FailureLimiter:
    """Slows guessing: a few wrong tokens close the door for a minute."""

    def __init__(self):
        self._failures, self._lock = deque(), threading.Lock()

    def blocked(self) -> bool:
        with self._lock:
            while self._failures and self._failures[0] < time.monotonic() - FAILURE_WINDOW:
                self._failures.popleft()
            return len(self._failures) >= FAILURE_LIMIT

    def record(self) -> None:
        with self._lock:
            self._failures.append(time.monotonic())


def require_operator(request: Request) -> None:
    expected = request.app.state.settings.operator_token
    if not expected or len(expected) < MIN_TOKEN_LENGTH:
        raise ApiError(404, ErrorCode.NOT_FOUND, 'Operator access is not enabled.')
    limiter = request.app.state.operator_failures
    scheme, _, given = request.headers.get('authorization', '').partition(' ')
    valid = scheme.casefold() == 'bearer' and hmac.compare_digest(given.strip().encode(), expected.encode())
    if valid:
        return
    if limiter.blocked():
        raise ApiError(429, ErrorCode.RATE_LIMITED, 'Too many attempts. Try again in a minute.')
    limiter.record()
    raise ApiError(401, ErrorCode.UNAUTHORIZED, 'Enter a valid operator token.')


router = APIRouter(prefix='/v1/operations', tags=['operations'], dependencies=[Depends(require_operator)])


def rows(conn, query, params=()):
    cursor = conn.execute(query, params)
    names = [column.name for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


@router.get('/overview')
def overview(request: Request, cohort: str | None = Query(None, max_length=40)):
    try:
        with connect(request) as conn:
            return pipeline_metrics(conn, cohort)
    except psycopg.Error as exc:
        raise unavailable(exc) from exc


@router.get('/records')
def records(request: Request):
    """Every published record with its monitoring state, most urgent first."""
    try:
        with connect(request) as conn:
            return {'staleAfterHours': STALE_AFTER.total_seconds() / 3600, 'records': rows(conn, """
                SELECT p.opportunity_id AS id, o.payload->>'scheme_name' AS name, o.payload->>'funder' AS provider, p.revision, p.freshness,
                       p.source_checked_at, m.last_run_at, m.last_success_at, m.next_run_at, m.last_outcome, m.last_category,
                       m.last_detail, coalesce(m.failures, 0) AS failures,
                       coalesce(m.last_success_at, p.source_checked_at) < now() - %s AS stale
                FROM publication_state p JOIN opportunities o ON o.id = p.opportunity_id
                LEFT JOIN monitor_state m ON m.opportunity_id = p.opportunity_id
                WHERE p.assurance = 'source_checked'
                ORDER BY (p.freshness <> 'current') DESC, m.next_run_at, p.opportunity_id""", (STALE_AFTER,))}
    except psycopg.Error as exc:
        raise unavailable(exc) from exc


@router.get('/records/{opportunity_id}')
def record_history(opportunity_id: str, request: Request):
    try:
        with connect(request) as conn:
            runs = rows(conn, """SELECT id, attempted_at, outcome, category, detail, reasons, seconds, trigger, revision, proposal
                                 FROM monitor_runs WHERE opportunity_id = %s ORDER BY attempted_at DESC LIMIT 50""", (opportunity_id,))
            revisions = rows(conn, """SELECT revision, checked_at, policy_version FROM opportunity_revisions
                                      WHERE opportunity_id = %s ORDER BY revision DESC""", (opportunity_id,))
    except psycopg.Error as exc:
        raise unavailable(exc) from exc
    if not revisions:
        raise ApiError(404, ErrorCode.OPPORTUNITY_NOT_FOUND, 'We could not find that record.')
    return {'id': opportunity_id, 'runs': runs, 'revisions': revisions}


@router.get('/candidates')
def candidates(request: Request):
    try:
        with connect(request) as conn:
            return {'candidates': rows(conn, """
                SELECT id, name, provider, country, official_url, study_levels, state, source_status, evidence_status,
                       failure_category, failure_reason, attempts, retries, last_attempt_at, next_attempt_at
                FROM candidates ORDER BY array_position(ARRAY['failed','on_hold','validating','extracted','fetched','queued',
                    'discovered','published'], state), id""")}
    except psycopg.Error as exc:
        raise unavailable(exc) from exc


@router.get('/candidates/{candidate_id}')
def candidate_history(candidate_id: str, request: Request):
    try:
        with connect(request) as conn:
            attempts = rows(conn, """SELECT number, trigger, started_at, seconds, fetched, first_extraction_ok, first_decision,
                                            model_retries, outcome, category, reasons, proposal, tokens
                                     FROM candidate_attempts WHERE candidate_id = %s ORDER BY number DESC LIMIT 50""", (candidate_id,))
            known = conn.execute('SELECT 1 FROM candidates WHERE id = %s', (candidate_id,)).fetchone()
    except psycopg.Error as exc:
        raise unavailable(exc) from exc
    if not known:
        raise ApiError(404, ErrorCode.NOT_FOUND, 'We could not find that candidate.')
    return {'id': candidate_id, 'attempts': attempts}


def _act(request, action, target, refusal):
    try:
        with connect(request) as conn:
            accepted = action(conn, target)
    except psycopg.Error as exc:
        raise unavailable(exc) from exc
    if not accepted:
        raise ApiError(409, ErrorCode.CONFLICT, refusal)
    return {'id': target, 'accepted': True}


@router.post('/candidates/{candidate_id}/retry', status_code=202)
def retry(candidate_id: str, request: Request):
    return _act(request, retry_candidate, candidate_id, 'Only a held or failed candidate that is not being processed can be retried.')


@router.post('/records/{opportunity_id}/recheck', status_code=202)
def recheck(opportunity_id: str, request: Request):
    return _act(request, recheck_record, opportunity_id, 'Only a published record can be rechecked.')
