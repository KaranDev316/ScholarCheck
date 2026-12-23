"""Awards whose official page could not be used yet, tried again without a person.

``content/backlog.json`` holds them with every official address known. A visit costs
no model use: it fetches the addresses, follows links that promise the terms (PDFs
too), and stops when the pages name the award, a study level and what it pays. Then
the award becomes an ordinary candidate. Otherwise the reason is recorded and the
next visit is weeks later. A site that refuses automated reading is respected.
"""

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg

from app.collect.links import rank_links
from app.collect.snapshot import FetchFailed, FetchRefused, collect
from app.ingest.queue import Candidate, DuplicateCandidate, page_names, register, says_enough, url_key
from app.publication.policy import APPROVED_SOURCE_HOSTS, source_host

FILE = Path(__file__).resolve().parents[3] / 'content/backlog.json'
MAX_PAGES = 8
# How long to leave a source alone, by what went wrong. A site that says no is asked again rarely.
AGAIN = {'unavailable': 7, 'rate_limited': 7, 'not_found': 30, 'unreadable': 30, 'not_provider': 90, 'incomplete': 30, 'blocked': 90, 'refused': 90}


def entries(path: Path = FILE) -> list[dict]:
    return json.loads(path.read_text(encoding='utf-8'))['awards'] if path.exists() else []


def from_provider(url: str, sites: list[str]) -> bool:
    """Another official body may repost a call; only the award's own provider is a source for it."""

    host = source_host(url)
    return any(host == site or host.endswith('.' + site) for site in sites)


def attempt(entry: dict, fetch) -> tuple[Candidate | None, str, str]:
    """``(candidate, result, detail)`` for one award."""

    names = [page_names(n) for n in entry['names']]
    waiting, seen, useful, problems = list(entry['urls']), set(), [], []
    while waiting and len(seen) < MAX_PAGES:
        url = waiting.pop(0)
        if url_key(url) in seen:
            continue
        seen.add(url_key(url))
        try:
            artifact = fetch(url)
        except FetchRefused as error:
            problems.append(('refused', str(error)))
            continue
        except FetchFailed as error:
            problems.append((error.kind, str(error)))
            continue
        if not from_provider(str(artifact.snapshot.url), entry['sites']):
            problems.append(('not_provider', f'{artifact.snapshot.url} is not the site of the provider'))
            continue
        text = page_names(artifact.snapshot.body)
        name = next((shown for shown, n in zip(entry['names'], names) if n in text), None)
        if name:
            useful.append((artifact.snapshot, name))
            if says_enough([s for s, _ in useful], name) is None:
                pages = [str(s.url) for s, _ in useful][-3:]
                # The page that names the award and says most comes first.
                return Candidate(id=entry['id'], name=entry['name'], provider=entry['provider'], country=entry['country'], official_url=pages[-1],
                                 supporting_urls=tuple(pages[:-1]), source_name=name, study_levels=tuple(entry.get('study_levels', ()))), 'recovered', pages[-1]
        waiting += [str(link.url) for link in rank_links(artifact.provenance.links, entry['name'])]
    if useful:
        return None, 'incomplete', says_enough([s for s, _ in useful], useful[-1][1]) or ''
    if problems:
        return None, *problems[0]
    return None, 'incomplete', 'No official page that was read names the award.'


def recover(conn: psycopg.Connection, *, fetch=None, now: datetime | None = None, path: Path = FILE, limit: int | None = None) -> dict[str, str]:
    """Visit what is due. Returns {award: result}."""

    now, results = now or datetime.now(UTC), {}
    fetch = fetch or (lambda url: collect(url, allowed_hosts=APPROVED_SOURCE_HOSTS))
    for entry in entries(path):
        key = 'award:' + entry['id']
        if entry.get('reserved'):
            continue
        if conn.execute('SELECT 1 FROM candidates WHERE id = %s', (entry['id'],)).fetchone():
            continue
        conn.execute('INSERT INTO listing_state (url, next_run_at) VALUES (%s, %s) ON CONFLICT DO NOTHING', (key, now))
        if conn.execute('SELECT next_run_at FROM listing_state WHERE url = %s', (key,)).fetchone()[0] > now:
            continue
        if limit is not None and len(results) >= limit:
            break
        candidate, result, detail = attempt(entry, fetch)
        if candidate:
            try:
                register(conn, candidate)
            except (DuplicateCandidate, ValueError) as error:
                result, detail = 'incomplete', str(error)
        results[entry['id']] = result
        conn.execute('UPDATE listing_state SET next_run_at = %s, last_run_at = %s, last_result = %s, found = %s WHERE url = %s',
                     (now + timedelta(days=AGAIN.get(result, 90)), now, re.sub(r'\s+', ' ', f'{result}: {detail}')[:500], int(result == 'recovered'), key))
    return results


__all__ = ['attempt', 'entries', 'recover']
