"""The candidate queue: registration, claiming, processing and safe retries.

A candidate is one award on one official page. It moves
``discovered -> queued -> fetched -> extracted -> validating`` and ends as
``published``, ``on_hold`` (read, but the evidence does not support a record) or
``failed`` (could not be read or processed). Each step is committed as it
happens and every attempt keeps its outcome, reasons and proposal, so nothing
disappears silently. ``ready`` is a verified record that waits for the automatic
release to open (``publication/release.py``).

Workers claim rows with ``FOR UPDATE SKIP LOCKED`` and a lease, so two workers
never process one candidate and a crashed one is picked up again. Nothing waits
for a person. A fault that may pass is retried within hours; everything else is
read again after days, then months (``LATER``). A page that has not changed since
the rules refused it is not sent to a model again: asking until a model agrees
would turn the gate into a lottery.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from app.collect.links import rank_links
from app.collect.safety import UnsafeAddress, check_url
from app.collect.snapshot import (
    FetchFailed, FetchRefused, SnapshotExists, collect, write_artifact,
)
from app.domain.models import VARIES
from app.models.public import COUNTRIES
from app.publication.approval import NotReleased, close_pending, current_revision, save_pending
from app.publication.assurance import LEVEL_NAMES, SOURCE_CODES, code_of
from app.publication.contracts import DecisionType
from app.publication.draft import DraftRefused
from app.publication.model_pass import ModelNotConfigured, ModelQuotaExhausted, ModelUnavailable
from app.publication.pipeline import validate
from app.publication.policy import APPROVED_SOURCE_HOSTS, is_approved_source
from app.publication.release import rules
from app.publication.self_check import SelfCorrecting, describe
from app.publication.store import NotAssured, SnapshotConflict, publish, read_snapshot, store_snapshot

log = logging.getLogger('scholarcheck.ingest')

LEASE = timedelta(minutes=30)
MAX_AUTOMATIC_RETRIES = 4
TRANSIENT = frozenset({'source_unavailable', 'source_rate_limited', 'model_unavailable'})
# When a held or blocked candidate is read again: pages change, sites come back.
LATER = tuple(timedelta(days=d) for d in (7, 30, 90))
SOON = {'model_quota': timedelta(hours=6), 'model_not_configured': timedelta(hours=6), 'internal': timedelta(hours=24)}
NEVER = frozenset({'out_of_scope'})
SOURCE_STATUS = {'source_not_found': 'not_found', 'source_blocked': 'blocked', 'source_refused': 'blocked',
                 'source_unavailable': 'unavailable', 'source_rate_limited': 'unavailable',
                 'source_unreadable': 'unreadable'}
LEVELS = frozenset({'bachelor', 'taught_master', 'research_master', 'doctoral'})


class DuplicateCandidate(ValueError):
    """The award is already in the queue or the catalogue."""


# Found on a provider's list of awards: the provider is known to list the award, not to give it.
LISTED = ('discovered', 'release-check')


@dataclass(frozen=True)
class Candidate:
    """One award to consider; ``source_name`` is its name as the page prints it."""

    id: str
    name: str
    provider: str
    country: str
    official_url: str
    source_name: str
    supporting_urls: tuple[str, ...] = ()
    apply_url: str | None = None
    study_levels: tuple[str, ...] = ()
    target: str | None = None
    cohort: str = 'catalogue'
    destinations: tuple[str, ...] = ()  # a fixed list of several countries; ``country`` is then VARIES

    @property
    def urls(self) -> list[str]:
        return list(dict.fromkeys([self.official_url, *self.supporting_urls]))

    @property
    def identity(self) -> dict:
        return {'id': self.id, 'scheme_name': self.name, 'funder': self.provider,
                'destinations': list(self.destinations) or [self.country],
                'links': {'summary_url': self.official_url, 'requirements_url': self.official_url,
                          'portal_url': self.apply_url or self.official_url}}


def url_key(url: str) -> str:
    """One form for addresses that lead to the same page."""

    split = urlsplit(url.strip())
    host = (split.hostname or '').removeprefix('www.')
    query = urlencode(sorted((k, v) for k, v in parse_qsl(split.query)
                             if not re.match(r'(?i)utm_|fbclid|gclid', k)))
    return urlunsplit(('', host, split.path.rstrip('/').casefold(), query, '')).lstrip('/')


def text_key(text: str) -> str:
    """Letters and digits only, accents removed, so punctuation cannot hide a duplicate."""

    plain = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()
    words = re.findall(r'[a-z0-9]+', plain.casefold())
    return ' '.join(w for w in words if w not in {'the', 'a', 'an', 'of', 'for', 'and'})


def page_names(text: str) -> str:
    return ' '.join(re.sub(r'[’‘]', "'", re.sub(r'[–—‑]', '-', text)).casefold().split())


# Words that do not tell two awards on one page apart.
COMMON = frozenset('a an the of for in at and to by with award awards scholarship scholarships fellowship fellowships grant grants bursary bursaries program programme programs programmes international university'.split())


def _same_award(conn, candidate: Candidate, keys: tuple[str, str, str]) -> str | None:
    """The candidate or published record that is this award under a slightly different name.

    One page may describe several awards, so the same address is not enough: one name
    must also hold every telling word of the other.
    """

    words = lambda name: set(text_key(name).split()) - COMMON
    mine = words(candidate.name)
    for identifier, name, provider, urls in conn.execute(
            """SELECT id, name, provider, ARRAY[official_url] FROM candidates WHERE url_key = %s
               UNION ALL
               SELECT r.opportunity_id, r.payload->>'scheme_name', r.payload->>'funder',
                      (SELECT array_agg(s.url) FROM revision_snapshots v JOIN source_snapshots s ON s.id = v.snapshot_id
                       WHERE v.opportunity_id = r.opportunity_id AND v.revision = r.revision)
               FROM opportunity_revisions r JOIN publication_state p ON (p.opportunity_id = r.opportunity_id AND p.revision = r.revision)
               WHERE p.assurance = 'source_checked'""", (keys[0],)).fetchall():
        if identifier == candidate.id:
            continue
        if (text_key(name or ''), text_key(provider or '')) == keys[1:]:
            return identifier
        theirs = words(name or '')
        if keys[0] in {url_key(u) for u in urls or ()} and mine and theirs and (mine <= theirs or theirs <= mine):
            return identifier
    return None


def register(conn: psycopg.Connection, candidate: Candidate) -> bool:
    """Add a candidate; False when this exact one is already registered."""

    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', candidate.id) or not 3 <= len(candidate.id) <= 80:
        raise ValueError(f'{candidate.id!r} is not a usable id')
    if not set(candidate.study_levels) <= LEVELS:
        raise ValueError(f'{candidate.id}: unknown study level')
    if candidate.destinations and (candidate.country != VARIES or len(set(candidate.destinations)) < 2
                                   or not set(candidate.destinations) <= COUNTRIES.keys()):
        raise ValueError(f'{candidate.id}: destinations lists two or more known countries, with country {VARIES}')
    for url in [*candidate.urls, *([candidate.apply_url] if candidate.apply_url else [])]:
        try:
            check_url(url)
        except UnsafeAddress as error:
            raise ValueError(f'{candidate.id}: {error}') from error
        if not is_approved_source(url, APPROVED_SOURCE_HOSTS):
            raise ValueError(f'{candidate.id}: {urlsplit(url).hostname} is not an approved official source')
    keys = (url_key(candidate.official_url), text_key(candidate.name), text_key(candidate.provider))
    with conn.transaction():
        existing = conn.execute('SELECT url_key, name_key FROM candidates WHERE id = %s', (candidate.id,)).fetchone()
        if existing:
            if tuple(existing) == keys[:2]:
                return False
            raise DuplicateCandidate(f'{candidate.id} is already registered for another award')
        twin = conn.execute(
            'SELECT id FROM candidates WHERE name_key = %s AND (url_key = %s OR provider_key = %s)',
            (keys[1], keys[0], keys[2])).fetchone()
        if twin:
            raise DuplicateCandidate(f'{candidate.id} duplicates {twin[0]}')
        if known := _same_award(conn, candidate, keys):
            raise DuplicateCandidate(f'{candidate.id} duplicates {known}')
        conn.execute(
            '''INSERT INTO candidates (id, name, provider, country, official_url, supporting_urls, apply_url,
                   study_levels, target, source_name, cohort, destinations, url_key, name_key, provider_key)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
            (candidate.id, candidate.name, candidate.provider, candidate.country, candidate.official_url,
             Jsonb(list(candidate.supporting_urls)), candidate.apply_url, list(candidate.study_levels),
             candidate.target, candidate.source_name, candidate.cohort, list(candidate.destinations), *keys))
    return True


def load_candidates(path: Path) -> list[Candidate]:
    rows = json.loads(path.read_text(encoding='utf-8'))['candidates']
    return [Candidate(**{**row, 'supporting_urls': tuple(row.get('supporting_urls', ())),
                         'study_levels': tuple(row.get('study_levels', ())),
                         'destinations': tuple(row.get('destinations', ()))}) for row in rows]


def claim(conn: psycopg.Connection, candidate_id: str | None = None, *, now: datetime | None = None) -> Candidate | None:
    """Lease the next due candidate, or the named one if it is waiting."""

    now = now or datetime.now(UTC)
    with conn.transaction():
        row = conn.execute(
            '''SELECT id, name, provider, country, official_url, source_name, supporting_urls, apply_url,
                      study_levels, target, cohort, destinations
               FROM candidates
               WHERE (%(id)s::text IS NULL OR id = %(id)s)
                 AND (lease_until IS NULL OR lease_until < %(now)s)
                 AND (state IN ('queued','fetched','extracted','validating')
                      OR (state IN ('failed','on_hold') AND next_attempt_at IS NOT NULL))
                 AND (next_attempt_at IS NULL OR next_attempt_at <= %(now)s)
               ORDER BY created_at, id FOR UPDATE SKIP LOCKED LIMIT 1''',
            {'id': candidate_id, 'now': now}).fetchone()
        if row is None:
            return None
        conn.execute('UPDATE candidates SET lease_until = %s, last_attempt_at = %s, updated_at = %s WHERE id = %s',
                     (now + LEASE, now, now, row[0]))
    return Candidate(row[0], row[1], row[2], row[3], row[4], row[5], tuple(row[6]), row[7], tuple(row[8]), row[9], row[10],
                     tuple(row[11]))


def requeue(conn: psycopg.Connection, candidate_id: str) -> bool:
    """Put a held or failed candidate back in the queue now."""

    with conn.transaction():
        row = conn.execute(
            '''UPDATE candidates SET state = 'queued', next_attempt_at = NULL, retries = 0, updated_at = now()
               WHERE id = %s AND state IN ('on_hold','failed','discovered')
                 AND (lease_until IS NULL OR lease_until < now()) RETURNING id''', (candidate_id,)).fetchone()
    return row is not None


def classify(error: BaseException) -> str:
    """The operator's category for a failure."""

    if isinstance(error, FetchFailed):
        return 'source_' + error.kind
    if isinstance(error, FetchRefused):
        return 'source_refused'
    if isinstance(error, ModelQuotaExhausted):
        return 'model_quota'
    if isinstance(error, ModelNotConfigured):
        return 'model_not_configured'
    if isinstance(error, ModelUnavailable):
        return 'model_unavailable'
    if isinstance(error, DraftRefused):
        return 'extraction'
    if isinstance(error, ValueError):  # includes pydantic and candidate refusals
        return 'extraction'
    return 'internal'


def hold_category(reasons: list[str]) -> str:
    codes = {code_of(r) for r in reasons} - {None}
    if 'not_a_degree' in codes:
        return 'out_of_scope'
    if codes:
        return 'incomplete_source' if codes <= SOURCE_CODES else 'second_reading' if any(c.startswith('second_') for c in codes) else 'assurance'
    text = ' '.join(reasons)
    if 'open review finding' in text:
        return 'review_finding'
    if 'conflicting material fact' in text:
        return 'conflicting_source'
    if 'leaves out something material' in text or 'marked not stated' in text:
        return 'omission'
    if 'evidence check returned' in text:
        return 'unsupported_claim'
    return 'gate_rule'


def later(category: str | None, deferrals: int) -> timedelta | None:
    """How long to wait before a candidate that ended without a record is tried again."""

    if category in NEVER:
        return None
    return SOON.get(category) or LATER[min(deferrals, len(LATER) - 1)]


def defer(conn: psycopg.Connection, candidate_id: str, reasons: list[str]) -> None:
    """Hold a candidate whose verified proposal no longer passes. The page may hold the
    answer, so the first new reading is due at once."""

    category = hold_category(reasons)
    conn.execute("""UPDATE candidates SET state = 'on_hold', evidence_status = 'insufficient', failure_category = %s, failure_reason = %s,
                    next_attempt_at = CASE WHEN %s THEN NULL ELSE now() END, updated_at = now() WHERE id = %s AND state = 'ready'""",
                 (category, '; '.join(reasons)[:2000], category in NEVER, candidate_id))


def retained(conn: psycopg.Connection, snapshot):
    """The stored copy of the same page text, so its first retrieval time is kept.

    Stored at once: two workers reading one page must share one copy, or the
    second could not publish what it read.
    """

    stored = read_snapshot(conn, snapshot.id)
    if stored is None:
        try:
            store_snapshot(conn, snapshot)
        except (psycopg.errors.UniqueViolation, SnapshotConflict):
            pass
        stored = read_snapshot(conn, snapshot.id)
    return stored


def _state(conn, candidate_id: str, state: str, **changes) -> None:
    fields = {'state': state, 'updated_at': datetime.now(UTC), **changes}
    names = ', '.join(f'{name} = %({name})s' for name in fields)
    with conn.transaction():
        conn.execute(f'UPDATE candidates SET {names} WHERE id = %(id)s', {**fields, 'id': candidate_id})


def check_source(conn: psycopg.Connection, candidate: Candidate, *, fetch=None,
                 audit_root: Path = Path('var/ingest')) -> tuple[str, str | None]:
    """Whether a waiting candidate's pages can be read and name the award. Uses no model."""

    fetch = fetch or (lambda url: collect(url, allowed_hosts=APPROVED_SOURCE_HOSTS))
    status, problem = 'accessible', None
    try:
        bodies = []
        for url in candidate.urls:
            artifact = fetch(url)
            try:
                write_artifact(artifact, audit_root / 'snapshots')
            except SnapshotExists as exists:
                if not exists.same_text:
                    raise
            bodies.append(page_names(artifact.snapshot.body))
        if not any(page_names(candidate.source_name) in body for body in bodies):
            status, problem = 'unreadable', f'the page does not name {candidate.source_name!r}'
    except (FetchFailed, FetchRefused) as error:
        status, problem = SOURCE_STATUS.get(classify(error), 'unknown'), str(error)
    with conn.transaction():
        conn.execute("""UPDATE candidates SET source_status = %s, failure_reason = %s, updated_at = now()
                        WHERE id = %s AND state IN ('discovered', 'queued')""", (status, problem, candidate.id))
    return status, problem


class SamePageRefused(Exception):
    """The pages and the rules are those of the last refusal, so its reasons still stand."""

    def __init__(self, category: str, reasons: list[str]) -> None:
        self.category, self.reasons = category, reasons
        super().__init__(category)


def _refused_before(conn, candidate_id: str, snapshots) -> tuple[str, list[str]] | None:
    row = conn.execute("""SELECT outcome, category, reasons, snapshot_ids, rules FROM candidate_attempts
                          WHERE candidate_id = %s ORDER BY number DESC LIMIT 1""", (candidate_id,)).fetchone()
    if row and row[0] == 'on_hold' and row[4] == rules() and {s.id for s in snapshots} <= set(row[3]):
        return row[1], row[2]
    return None


def _supporting(candidate: Candidate, artifacts, fetch, audit_root: Path, conn) -> list:
    """Up to two more official pages that the award's own page links to."""

    held, found = {url_key(str(a.snapshot.url)) for a in artifacts}, []
    links = {link.url: link for a in artifacts for link in a.provenance.links if url_key(str(link.url)) not in held}
    for link in rank_links(links.values(), candidate.source_name):
        if len(found) == 2:
            break
        try:
            artifact = fetch(str(link.url))
        except (FetchFailed, FetchRefused):
            continue
        # A page of the same site that never mentions the award may describe another one.
        if page_names(candidate.source_name) not in page_names(artifact.snapshot.body):
            continue
        try:
            write_artifact(artifact, audit_root / 'snapshots')
        except SnapshotExists as exists:
            if not exists.same_text:
                continue
        found.append(retained(conn, artifact.snapshot))
    return found


LEVEL_NAMED = re.compile('|'.join(p.pattern for p in LEVEL_NAMES.values()), re.I)
MONEY_NAMED = re.compile(r'\btuition|\bstipend|\ballowance|\bliving (?:costs|expenses)|\bairfare|\bflight|\bfully[- ]funded|\bfull scholarship|[$€£¥]\s?\d|\b(?:EUR|USD|GBP|AUD|CAD|JPY|INR|CHF)\b\s?\d'
                         r'|\d\s?(?:€|EUR|USD|euros?)\b|\bmatr[íi]cula|\barancel|\bmanutenci[óo]n|\bmensalidade|\bfrais d|\bper month|\bmonthly\b|\bwaiver|\bfees? (?:are|is|will be) (?:covered|paid|waived)', re.I)


def says_enough(snapshots, name: str) -> str | None:
    """What the pages lack for a record to be possible, or None. Costs nothing, so it runs before any model."""

    text = '\n'.join(s.body for s in snapshots)
    if not any(page_names(name) in page_names(s.body) for s in snapshots):
        return f'the page does not name {name!r}'
    missing = [what for what, pattern in (('a study level', LEVEL_NAMED), ('what the award pays', MONEY_NAMED)) if not pattern.search(text)]
    return f'the pages held do not say {" or ".join(missing)}' if missing else None


class _Progress:
    """An adapter wrapper that records how far a candidate has got."""

    def __init__(self, inner, before):
        self.inner, self.before = inner, before

    def __call__(self, payload):
        self.before()
        return self.inner(payload)

    @property
    def last_metadata(self):
        return getattr(self.inner, 'last_metadata', {})

    @property
    def last_draft(self):
        return getattr(self.inner, 'last_draft', None)


def process(conn: psycopg.Connection, candidate: Candidate, extractor, checker, *, fetch=None,
            audit_root: Path = Path('var/ingest'), trigger: str = 'queue', now: datetime | None = None, reader=None) -> str:
    """Run one claimed candidate through to published, ready, on hold or failed.

    ``conn`` must be in autocommit so each step is visible while work continues.
    """

    started = now or datetime.now(UTC)
    clock = datetime.now(UTC)
    fetch = fetch or (lambda url: collect(url, allowed_hosts=APPROVED_SOURCE_HOSTS))
    requested = conn.execute('SELECT next_trigger FROM candidates WHERE id = %s', (candidate.id,)).fetchone()[0]
    trigger = requested if trigger == 'queue' else trigger
    number = conn.execute('SELECT coalesce(max(number), 0) + 1 FROM candidate_attempts WHERE candidate_id = %s',
                          (candidate.id,)).fetchone()[0]
    audit = audit_root / candidate.id / f'{number:03d}-{uuid4().hex[:8]}'
    snapshots, artifacts, outcome, category, reasons = [], [], 'failed', None, []
    fetched = False
    try:
        for url in candidate.urls:
            artifact = fetch(url)
            try:
                write_artifact(artifact, audit_root / 'snapshots')
            except SnapshotExists as exists:
                if not exists.same_text:
                    raise
            artifacts.append(artifact)
            snapshots.append(retained(conn, artifact.snapshot))
        fetched = True
        _state(conn, candidate.id, 'fetched', source_status='accessible')
        completed = False
        if says_enough(snapshots, candidate.source_name):
            snapshots += _supporting(candidate, artifacts, fetch, audit_root, conn)
            completed = True
            if lacking := says_enough(snapshots, candidate.source_name):
                raise SamePageRefused('extraction' if 'does not name' in lacking else 'incomplete_source', [lacking])
        if trigger == 'queue' and (known := _refused_before(conn, candidate.id, snapshots)):
            raise SamePageRefused(*known)
        def read(pages, folder):
            return validate(
                pages, SelfCorrecting(extractor, retries=1),
                _Progress(checker, lambda: _state(conn, candidate.id, 'validating')), folder,
                target=candidate.target, identity=candidate.identity, study_levels=list(candidate.study_levels), repairs=1, reader=reader,
                listed=candidate.cohort in LISTED)
        result = read(snapshots, audit)
        if not completed and any(code_of(r) in SOURCE_CODES for r in result[2].reasons):
            # The page itself does not say enough. One look at the pages it links to, then decide.
            more = _supporting(candidate, artifacts, fetch, audit_root, conn)
            if more:
                snapshots += more
                audit = audit.with_name(audit.name + '-more')
                result = read(snapshots, audit)
        record, report, decision = result[0].opportunity, result[1], result[2]
        _state(conn, candidate.id, 'extracted')
        if decision.decision is DecisionType.PUBLISH:
            try:
                publish(conn, record, report, snapshots)
                outcome = 'published'
                close_pending(conn, record.id, 'resolved')
            except NotReleased as needed:
                known = current_revision(conn, record.id)
                save_pending(conn, record.id, kind='change' if known else 'new', status='ready',
                             base_revision=known[0] if known else None, hashes={str(s.url): s.content_hash for s in snapshots},
                             record=record, report=report, snapshot_ids=[s.id for s in snapshots], changes=needed.changes,
                             waiting_for=needed.waiting_for)
                outcome, category = 'ready', 'ready'
                reasons = [f'Every check passed. It is published automatically when the release opens ({needed.waiting_for}).']
            except NotAssured as refused:
                outcome, reasons = 'on_hold', refused.reasons
                category = hold_category(reasons)
        else:
            outcome, reasons = 'on_hold', list(decision.reasons)
            category = hold_category(reasons)
    except SamePageRefused as same:
        outcome, category, reasons = 'on_hold', same.category, same.reasons
    except Exception as error:
        category = classify(error)
        reasons = list(getattr(error, 'problems', None) or [describe(error)])
        # The page was read but no acceptable record came of it: evidence, not a fault.
        outcome = 'on_hold' if category == 'extraction' else 'failed'
        if category == 'internal':
            log.exception('candidate %s failed', candidate.id)

    measures = attempt_measures(audit)
    retry_at = None
    retries, deferrals = conn.execute('SELECT retries, deferrals FROM candidates WHERE id = %s', (candidate.id,)).fetchone()
    if outcome == 'failed' and category in TRANSIENT and retries < MAX_AUTOMATIC_RETRIES:
        retries += 1
        retry_at = started + timedelta(hours=min(24, 2 ** (retries - 1)))
    elif outcome in ('failed', 'on_hold'):
        if wait := later(category, deferrals):
            retry_at, deferrals = started + wait, deferrals + (category not in SOON)
    else:
        retries = deferrals = 0
    with conn.transaction():
        conn.execute(
            '''INSERT INTO candidate_attempts (id, candidate_id, number, trigger, started_at, seconds, fetched,
                   first_extraction_ok, first_decision, model_retries, outcome, category, reasons, snapshot_ids,
                   proposal, models, tokens, audit, rules)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
            (uuid4(), candidate.id, number, trigger, started, round((datetime.now(UTC) - clock).total_seconds(), 1),
             fetched, measures['first_extraction_ok'], measures['first_decision'], measures['model_retries'], outcome,
             category, Jsonb(reasons), Jsonb([s.id for s in snapshots]),
             Jsonb(measures['proposal']) if measures['proposal'] else None,
             Jsonb({'extract': getattr(extractor, 'model', None), 'check': getattr(checker, 'model', None)}),
             measures['tokens'], str(audit), rules()))
        _state(conn, candidate.id, outcome, attempts=number, retries=retries, deferrals=deferrals, next_attempt_at=retry_at, lease_until=None, next_trigger='queue',
               failure_category=category, failure_reason='; '.join(reasons)[:2000] or None,
               evidence_status={'published': 'sufficient', 'ready': 'sufficient', 'on_hold': 'insufficient'}.get(outcome, 'unknown'),
               source_status='accessible' if fetched else SOURCE_STATUS.get(category, 'unknown'))
    log.info('candidate=%s attempt=%s outcome=%s category=%s', candidate.id, number, outcome, category)
    return outcome


def attempt_measures(audit: Path) -> dict:
    """What the retained audit says happened on the first try and after retries."""

    def read(name):
        path = audit / name
        return json.loads(path.read_text()) if path.exists() else None
    call = read('extraction-call.json') or {}
    problems = call.get('problems_by_attempt') or []
    first_ok = (not problems[0]) if problems else None
    tried = read('attempts.json') or []
    first_decision = tried[0]['decision'] if tried else None
    if first_ok is False:  # the first draft itself was refused; a retry decided this
        first_decision = 'hold'
    calls = [read(p.name) for p in sorted(audit.glob('extraction*-call.json'))] if audit.exists() else []
    drafts = sum((c or {}).get('attempts', 1) for c in calls)
    usage = read('usage.json') or {}
    return {'first_extraction_ok': first_ok, 'first_decision': first_decision, 'model_retries': max(0, drafts - 1),
            'proposal': read('proposal.json') or read(f'attempt-{len(tried)}-proposal.json'),
            'tokens': (usage.get('totals') or {}).get('total_tokens')}


__all__ = ['Candidate', 'DuplicateCandidate', 'check_source', 'claim', 'classify', 'defer', 'hold_category', 'load_candidates',
           'process', 'register', 'requeue', 'retained', 'says_enough', 'text_key', 'url_key']
