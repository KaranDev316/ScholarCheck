"""``python -m app.discover.scholarfahad`` — list awards that Scholar Fahad links to.

The site is static. Its search page loads every listing from one public file,
``/search-index.json``, and each listing page names the provider's official site.
We read both to learn which official pages exist, and keep only what identifies
an award. The site's own summaries and articles are not kept: its terms ask that
they are not republished, and a record must come from the official page anyway.

The result is a file of leads for review. It registers nothing: a lead still
needs its host approved and its details written into ``content/candidates.json``.
"""

import argparse
import json
import re
from collections import Counter
from collections.abc import Callable
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

from app.collect.robots import RobotsRules
from app.collect.snapshot import ROBOTS_AGENT, FetchFailed, FetchRefused, fetch_page
from app.ingest.queue import load_candidates, url_key
from app.publication.policy import APPROVED_SOURCE_HOSTS, is_approved_source

SITE = 'https://scholarfahad.com'
ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUT = ROOT / 'var/discovery/scholarfahad.json'
NOT_AWARDS = frozenset({'Guide', 'Success story'})
# The site does not separate taught from research master's, so a reviewer must.
LEVELS = {'undergraduate': 'bachelor', 'masters': 'master', 'phd': 'doctoral'}


class _OfficialLink(HTMLParser):
    """The link in the "Official site" row of a listing's key facts."""

    def __init__(self) -> None:
        super().__init__()
        self.term: str | None = None
        self.in_term = False
        self.url: str | None = None

    def handle_starttag(self, tag, attrs):
        if tag == 'dt':
            self.in_term, self.term = True, ''
        elif tag == 'a' and self.url is None and (self.term or '').strip().casefold() == 'official site':
            self.url = dict(attrs).get('href')

    def handle_endtag(self, tag):
        if tag == 'dt':
            self.in_term = False
        elif tag == 'dl':
            self.term = None

    def handle_data(self, data):
        if self.in_term:
            self.term += data


def official_link(html: str) -> str | None:
    """The provider address a listing page gives, or None when it gives none."""

    parser = _OfficialLink()
    parser.feed(html)
    url = (parser.url or '').strip()
    split = urlsplit(url)
    return url if split.scheme in ('http', 'https') and split.hostname else None


def listings(payload: str) -> list[dict]:
    """The awards in the search index, without the site's own summaries."""

    rows = json.loads(payload)
    if not isinstance(rows, list):
        raise ValueError('the search index is no longer a list')
    found = []
    for row in rows:
        # The published file ends with a null.
        if not row or row.get('k') in NOT_AWARDS:
            continue
        deadline = row.get('d') or None
        found.append({
            'name': row['t'],
            # Some addresses are published with characters a request cannot carry.
            'listing_url': quote(urljoin(SITE, row['u']), safe="%/:?=&#+,;@!$'()*~"),
            'kind': row.get('k') or None,
            'country': row.get('c') or None,
            'study_levels': [LEVELS.get(level, level) for level in (row.get('l') or '').split()],
            'deadline_hint': deadline if deadline and re.fullmatch(r'\d{4}-\d\d-\d\d', deadline) else None,
        })
    if not found:
        raise ValueError('the search index lists no awards')
    return found


def read(url: str) -> str:
    fetched = fetch_page(url)
    if fetched.is_redirect:
        raise FetchFailed(f'{url} redirects to {fetched.location}')
    return fetched.text()


def discover(*, fetch: Callable[[str], str] = read, known: dict[str, str] | None = None,
             registered: frozenset[str] = frozenset(), limit: int | None = None,
             save: Callable[[list[dict]], None] = lambda leads: None) -> list[dict]:
    """Every listing with its official address. ``known`` spares pages already read.

    ``save`` is given the leads so far after every 25, so a stopped run can resume.
    """

    known = known or {}
    rules = RobotsRules.parse(fetch(f'{SITE}/robots.txt'))

    def allowed(url: str) -> str:
        if urlsplit(url).netloc != urlsplit(SITE).netloc:
            raise FetchRefused(f'{url} is not on {SITE}')
        if not rules.allows(url, user_agent=ROBOTS_AGENT):
            raise FetchRefused(f'{url} may not be fetched')
        return fetch(url)

    leads = []
    for lead in listings(allowed(f'{SITE}/search-index.json'))[:limit]:
        official, problem = known.get(lead['listing_url']), None
        if official is None:
            try:
                official = official_link(allowed(lead['listing_url']))
                problem = None if official else 'the listing names no official site'
            except (FetchFailed, FetchRefused) as error:
                problem = str(error)
        leads.append({
            **lead, 'official_url': official, 'problem': problem,
            'host_approved': bool(official) and is_approved_source(official, APPROVED_SOURCE_HOSTS),
            'already_candidate': bool(official) and url_key(official) in registered,
        })
        if len(leads) % 25 == 0:
            save(leads)
    save(leads)
    return leads


def main() -> None:
    parser = argparse.ArgumentParser(prog='python -m app.discover.scholarfahad')
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    parser.add_argument('--limit', type=int)
    parser.add_argument('--refresh', action='store_true', help='read every listing page again')
    args = parser.parse_args()

    known = {}
    if args.out.exists() and not args.refresh:
        known = {lead['listing_url']: lead['official_url']
                 for lead in json.loads(args.out.read_text(encoding='utf-8'))['leads'] if lead['official_url']}
    registered = frozenset(url_key(url) for candidate in load_candidates(ROOT / 'content/candidates.json')
                           for url in candidate.urls)
    args.out.parent.mkdir(parents=True, exist_ok=True)

    def save(leads: list[dict]) -> None:
        args.out.write_text(json.dumps({
            'source': SITE,
            'note': 'Leads only. Nothing here is evidence; check every value on the official page.',
            'leads': leads}, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')

    leads = discover(known=known, registered=registered, limit=args.limit, save=save)
    hosts = Counter(urlsplit(lead['official_url']).hostname for lead in leads
                    if lead['official_url'] and not lead['host_approved'])
    print(f"{len(leads)} listings, {sum(bool(x['official_url']) for x in leads)} with an official link, "
          f"{sum(x['host_approved'] for x in leads)} on approved hosts, "
          f"{sum(x['already_candidate'] for x in leads)} already candidates")
    print('hosts not yet approved, most listed first:')
    for host, count in hosts.most_common(20):
        print(f'  {count}\t{host}')
    print(args.out)


if __name__ == '__main__':
    main()
