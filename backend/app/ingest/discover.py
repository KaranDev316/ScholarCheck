"""Finding awards without a person: official listing pages, read on a schedule.

``content/discovery.json`` names pages on which a provider lists its awards. Each
is fetched under the same access rules as any source; links whose words name an
award become candidates. No model is used: a wrong candidate costs one reading and
is then refused by the checks, so this step may be generous but is bounded.
"""

import hashlib
import json
import logging
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg

from app.collect.links import page_links
from app.collect.snapshot import FetchFailed, FetchRefused, fetch_page, read_robots
from app.ingest.queue import Candidate, DuplicateCandidate, register
from app.publication.policy import APPROVED_SOURCE_HOSTS, is_approved_source

log = logging.getLogger('scholarcheck.discover')

FILE = Path(__file__).resolve().parents[3] / 'content/discovery.json'
CADENCE = timedelta(days=7)
MAX_NEW = 10  # per listing and visit, so one page cannot use up the budget
AWARD = re.compile(r'\b(?:scholarships?|fellowships?|studentships?|bursar(?:y|ies)|awards?|becas?|bolsas?|bourses?|stipend(?:ium|ien)|grants?)\b', re.I)
# Outside the catalogue, or a page about awards in general.
NOT_AN_AWARD = re.compile(r'\b(?:postdoc\w*|post-doc\w*|exchange|travel|conference|internships?|staff|teaching|book|prizes?|alumni|high school|schools?|short[- ]course|summer|emergency|hardship|childcare'
                          r'|how to|apply|search|find|view all|browse|all scholarships|other|types of|about|faqs?|contact|news|login|manage|policy|terms|applying|check|details|organi[sz]ing|recipients?|winners?|discontinued|mentoring|dissertation|startup|participation|past|closed)\b', re.I)


def listings(path: Path = FILE) -> list[dict]:
    return json.loads(path.read_text(encoding='utf-8'))['listings'] if path.exists() else []


# Words that a heading about awards in general is made of; an award has at least one more.
GENERAL = re.compile(r'\b(?:awards?|scholarships?|fellowships?|grants?|bursar(?:y|ies)|studentships?|loans?|funding|funded|donor|fees?|financ\w+|aid|research|project|management|student|students|studies|study|international|foreign'
                     r'|graduate|postgraduate|undergraduate|masters?|phd|doctoral|programmes?|programs?|page|external|internal|university|government|country|based|home|status|host|organi[sz]ations?|holder|excellence|merit|taught|prof'
                     r'|living|in|for|and|the|of|or|to|by|your|you|with|as|a|an|on|at|s)\b|[^\w\s]|\d+', re.I)


# Column headings and help pages stand between the awards of a listing.
HELP_PAGE = re.compile(r'\b(?:guidelines?|handbook|faqs?|policy|policies|how to)\b|^(?:award|scholarship) (?:name|title|type|value)$', re.I)


def names_award(text: str, _url: str = '') -> bool:
    text = clean_name(text)
    if HELP_PAGE.search(text):
        return False
    return 2 <= len(text.split()) <= 16 and bool(AWARD.search(text)) and not NOT_AN_AWARD.search(text) and bool(re.search(r'\b[A-ZÀ-Þ]\w', GENERAL.sub(' ', text)))


def clean_name(text: str) -> str:
    text = re.sub(r'^(?:Article )?Image\s+', '', text)
    return re.sub(r'\s+(?:\(.*?\)|[|–-] .*|page)$', '', text).strip()


def read_listing(url: str):
    """The page's bytes, refused when robots.txt or the host rules say no."""

    for _ in range(4):
        if not is_approved_source(url, APPROVED_SOURCE_HOSTS):
            raise FetchRefused(f'{url} is not an approved official source')
        if not (rules := read_robots(url)).allowed:
            raise FetchRefused(f'{url} may not be fetched: {rules.detail}')
        page = fetch_page(url)
        if not page.is_redirect:
            return page
        url = page.location or ''
    raise FetchFailed('the listing redirects too many times', kind='unavailable')


def candidates_on(page, listing: dict) -> list[Candidate]:
    found, seen = [], set()
    for link in page_links(page.text(), page.url, keep=names_award):
        name = clean_name(link.text)
        slug = re.sub(r'[^a-z0-9]+', '-', f"{listing['prefix']} {name}".casefold()).strip('-')[:80].strip('-')
        if slug in seen or not names_award(name):
            continue
        seen.add(slug)
        found.append(Candidate(id=slug, name=name, provider=listing['provider'], country=listing['country'], official_url=str(link.url),
                               source_name=name, target=f"{name} ({listing['provider']})", cohort='discovered'))
    return found


def discover(conn: psycopg.Connection, *, fetch=read_listing, now: datetime | None = None, path: Path = FILE) -> dict[str, str]:
    """Visit every listing that is due and register what is new. Returns {url: result}."""

    now, results = now or datetime.now(UTC), {}
    for listing in listings(path):
        url = listing['url']
        conn.execute('INSERT INTO listing_state (url, next_run_at) VALUES (%s, %s) ON CONFLICT DO NOTHING', (url, now))
        due, last = conn.execute('SELECT next_run_at, last_hash FROM listing_state WHERE url = %s', (url,)).fetchone()
        if due > now:
            continue
        added, wait, digest = 0, CADENCE, last
        try:
            page = fetch(url)
            named = candidates_on(page, listing)
            digest = hashlib.sha256('\n'.join(sorted(c.official_url for c in named)).encode()).hexdigest()
            remaining = 0
            for candidate in named if digest != last else ():
                if added == MAX_NEW:
                    remaining += 1
                    continue
                try:
                    added += register(conn, candidate)
                except (DuplicateCandidate, ValueError) as refused:
                    log.info('not registered: %s', refused)
            if remaining:  # the rest is taken on the next visits
                wait, digest = timedelta(days=1), last
            results[url] = f'{added} new of {len(named)} named'
        except (FetchFailed, FetchRefused) as error:
            results[url] = f'not read: {error}'
        conn.execute("""UPDATE listing_state SET next_run_at = %s, last_run_at = %s, last_hash = %s, last_result = %s, found = found + %s WHERE url = %s""",
                     (now + wait, now, digest, results[url][:500], added, url))
    return results


__all__ = ['candidates_on', 'discover', 'listings', 'names_award']
