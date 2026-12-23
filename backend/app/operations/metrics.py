"""Pipeline measures, computed from stored attempts and runs only.

Rates are always ``count of total`` so a denominator is never hidden. Attempts
that ended because the source or the model service was unreachable say nothing
about extraction, so extraction rates use each candidate's first *completed*
attempt: one that read the page and reached a decision about its content.
"""
from datetime import UTC, datetime, timedelta

from app.monitoring.worker import STALE_AFTER
from app.publication.release import paused, reliability

INFRASTRUCTURE = ('source_unavailable', 'source_rate_limited', 'source_not_found', 'source_blocked', 'source_refused',
                  'source_unreadable', 'model_unavailable', 'model_quota', 'model_not_configured', 'internal')
LEVELS = {'bachelor': "Bachelor's", 'taught_master': "Master's", 'research_master': "Master's", 'doctoral': 'PhD'}


def _rate(count, total):
    return {'count': count, 'total': total, 'percent': round(100 * count / total, 1) if total else None}


def monitoring_health(conn, now: datetime, overdue: int, stale: int) -> dict:
    """Whether rechecks are really happening, in terms an operator can act on."""

    beat = conn.execute("""SELECT started_at, seen_at, interval_seconds, model_status FROM worker_heartbeats
                           WHERE name = 'monitoring'""").fetchone()
    running = bool(beat) and (now - beat[1]).total_seconds() < max(300, 3 * beat[2])
    outage = conn.execute("""SELECT category FROM monitor_runs WHERE category IN ('model_unavailable','model_quota','model_not_configured')
                             AND attempted_at > %s AND NOT EXISTS (SELECT 1 FROM monitor_runs later WHERE later.attempted_at > monitor_runs.attempted_at
                                 AND (later.outcome = 'published' OR later.proposal IS NOT NULL)) ORDER BY attempted_at DESC LIMIT 1""", (now - timedelta(hours=24),)).fetchone()
    problems = []
    if not running:
        problems.append('The recheck scheduler is not running, so no source is being checked.')
    if beat and beat[3] != 'configured':
        problems.append('No model key is set for the scheduler. Changes are found and saved, but not read.')
    elif outage:
        problems.append({'model_quota': 'The model account ran out of credit in the last 24 hours. Add credit; saved changes are then read.',
                         'model_not_configured': 'The model service refused the key in the last 24 hours. Correct it; saved changes are then read.'
                         }.get(outage[0], 'The model service was unreachable in the last 24 hours. Saved changes are retried.'))
    if overdue:
        problems.append(f'{overdue} records are more than 2 hours late for their recheck.')
    if stale:
        problems.append(f'{stale} records have had no successful check for {STALE_AFTER.total_seconds() / 3600:g} hours.')
    return {'scheduler_running': running, 'scheduler_seen_at': beat[1].isoformat() if beat else None,
            'model_status': beat[3] if beat else 'unknown', 'problems': problems}


def pipeline_metrics(conn, cohort: str | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    scope = {'cohort': cohort, 'infra': list(INFRASTRUCTURE), 'now': now, 'stale': now - STALE_AFTER}
    one = lambda query: conn.execute(query, scope).fetchone()
    mine = '(%(cohort)s::text IS NULL OR c.cohort = %(cohort)s)'

    discovered, fetched, proposed, published = one(f"""
        SELECT count(*),
               count(*) FILTER (WHERE c.source_status = 'accessible' OR EXISTS (SELECT 1 FROM candidate_attempts a WHERE a.candidate_id = c.id AND a.fetched)),
               count(*) FILTER (WHERE EXISTS (SELECT 1 FROM candidate_attempts a WHERE a.candidate_id = c.id AND a.proposal IS NOT NULL)),
               count(*) FILTER (WHERE EXISTS (SELECT 1 FROM candidate_attempts a WHERE a.candidate_id = c.id AND a.outcome IN ('published', 'ready')))
        FROM candidates c WHERE {mine}""")
    completed, first_extract, first_publish, after_retry, refused, retried = one(f"""
        WITH first AS (
            SELECT DISTINCT ON (a.candidate_id) a.* FROM candidate_attempts a JOIN candidates c ON c.id = a.candidate_id
            WHERE {mine} AND a.fetched AND (a.category IS NULL OR NOT a.category = ANY(%(infra)s))
            ORDER BY a.candidate_id, a.number)
        SELECT count(*), count(*) FILTER (WHERE first_extraction_ok),
               count(*) FILTER (WHERE first_extraction_ok AND first_decision = 'publish'),
               count(*) FILTER (WHERE outcome IN ('published', 'ready')),
               count(*) FILTER (WHERE outcome = 'on_hold' AND category <> 'extraction'),
               count(*) FILTER (WHERE model_retries > 0) FROM first""")
    attempts, fetch_failures, seconds, tokens = one(f"""
        SELECT count(*), count(*) FILTER (WHERE NOT a.fetched),
               avg(a.seconds) FILTER (WHERE a.fetched AND (a.category IS NULL OR NOT a.category = ANY(%(infra)s))),
               sum(a.tokens)
        FROM candidate_attempts a JOIN candidates c ON c.id = a.candidate_id WHERE {mine}""")
    failures = [{'category': k, 'attempts': n} for k, n in conn.execute(f"""
        SELECT a.category, count(*) FROM candidate_attempts a JOIN candidates c ON c.id = a.candidate_id
        WHERE {mine} AND a.category IS NOT NULL AND a.outcome IN ('on_hold', 'failed') GROUP BY 1 ORDER BY 2 DESC, 1""", scope)]
    states = dict(conn.execute(f'SELECT state, count(*) FROM candidates c WHERE {mine} GROUP BY 1', scope).fetchall())

    live, scheduled, rechecked, stale, attention, overdue = one("""
        SELECT count(*), count(m.opportunity_id), count(m.last_success_at),
               count(*) FILTER (WHERE coalesce(m.last_success_at, p.source_checked_at) < %(stale)s),
               count(*) FILTER (WHERE p.freshness <> 'current'),
               count(*) FILTER (WHERE m.next_run_at < %(now)s - interval '2 hours')
        FROM publication_state p LEFT JOIN monitor_state m USING (opportunity_id) WHERE p.assurance = 'source_checked'""")
    runs = dict(conn.execute('SELECT outcome, count(*) FROM monitor_runs GROUP BY 1').fetchall())
    good_runs = sum(runs.get(k, 0) for k in ('unchanged', 'immaterial', 'published'))
    last_run = one('SELECT max(attempted_at) FROM monitor_runs')[0]
    next_run = one("""SELECT min(m.next_run_at) FROM monitor_state m JOIN publication_state p USING (opportunity_id)
                      WHERE p.assurance = 'source_checked'""")[0]
    waiting = dict(conn.execute("""SELECT status, count(*) FROM pending_revisions
                                   WHERE status IN ('detected','ready','held') GROUP BY 1""").fetchall())
    oldest = one("SELECT min(created_at) FROM pending_revisions WHERE status IN ('detected','ready','held')")[0]
    origins = dict(conn.execute("""SELECT coalesce(v.origin, 'unrecorded'), count(*) FROM publication_state p
        LEFT JOIN revision_provenance v USING (opportunity_id, revision) WHERE p.assurance = 'source_checked' GROUP BY 1""").fetchall())
    actions = dict(conn.execute('SELECT action, count(*) FROM operator_actions GROUP BY 1').fetchall())
    interventions = one('SELECT count(*) FROM operator_actions')[0]
    levels: dict[str, int] = {}
    for (payload,) in conn.execute("""SELECT r.payload FROM opportunity_revisions r JOIN publication_state p
            ON (p.opportunity_id = r.opportunity_id AND p.revision = r.revision) WHERE p.assurance = 'source_checked'"""):
        for name in {LEVELS[x['degree_level']] for x in payload.get('programmes', [])}:
            levels[name] = levels.get(name, 0) + 1

    return {
        'generated_at': now.isoformat(), 'cohort': cohort,
        'funnel': [{'stage': label, 'count': count} for label, count in (
            ('Candidates discovered', discovered), ('Sources fetched', fetched), ('Proposals generated', proposed),
            ('Passed the evidence checks', published))],
        'catalogue': {'published': live, 'by_level': levels, 'scheduled': _rate(scheduled, live),
                      'rechecked': _rate(rechecked, live), 'stale': stale, 'needs_attention': attention, 'overdue': overdue},
        'extraction': {'first_extraction': _rate(first_extract, completed), 'first_publication': _rate(first_publish, completed),
                       'publication_after_retry': _rate(after_retry, completed), 'validation_refused': _rate(refused, completed),
                       'retried': _rate(retried, completed), 'fetch_failed': _rate(fetch_failures, attempts),
                       'mean_seconds': round(float(seconds), 1) if seconds is not None else None, 'tokens': int(tokens or 0)},
        'failures': failures, 'candidate_states': states,
        'monitoring': {'runs': sum(runs.values()), 'outcomes': runs, 'successful_runs': _rate(good_runs, sum(runs.values())),
                       'last_run_at': last_run.isoformat() if last_run else None,
                       'next_run_at': next_run.isoformat() if next_run else None},
        'pending': {'ready': waiting.get('ready', 0), 'held': waiting.get('held', 0),
                    'waiting_for_model': waiting.get('detected', 0), 'oldest_at': oldest.isoformat() if oldest else None},
        'release': dict(zip(('open', 'why'), reliability())) | {'paused': paused(conn)},
        'health': monitoring_health(conn, now, overdue, stale),
        'origins': origins, 'operator_actions': actions,
        'manual_interventions': interventions,
    }
