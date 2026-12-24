"""Discovery keeps pointers to official pages and nothing the site wrote."""

import json

import pytest

from app.collect.snapshot import FetchFailed
from app.discover.scholarfahad import SITE, discover, listings, official_link
from app.ingest.queue import url_key

ROW = {'t': 'Example Award 2027', 'u': '/scholarships/example/', 'c': 'Canada', 'k': 'Scholarship',
       'f': 'Fully funded', 'l': 'masters phd', 'd': '2027-01-08', 's': 'The site wrote this.'}
GUIDE = {**ROW, 'k': 'Guide', 'u': '/guides/example/'}
PAGE = '''<a href="https://ads.example/">Ad</a><dl><dt>Deadline</dt><dd><a href="/x/">8 January</a></dd>
<dt>Official site</dt><dd><a href="https://www.grad.ubc.ca/a?x=1&amp;y=2">ubc</a></dd></dl>
<a href="https://facebook.com/">Share</a>'''


def site(page=PAGE, robots='User-agent: *\nAllow: /\n', rows=(ROW, GUIDE, None)):
    asked = []

    def fetch(url):
        asked.append(url)
        if url.endswith('robots.txt'):
            return robots
        if url.endswith('search-index.json'):
            return json.dumps(rows)
        if isinstance(page, Exception):
            raise page
        return page
    return fetch, asked


def test_official_link_ignores_every_other_link():
    assert official_link(PAGE) == 'https://www.grad.ubc.ca/a?x=1&y=2'
    assert official_link('<dl><dt>Deadline</dt></dl><a href="https://a.example/">x</a>') is None
    assert official_link('<dt>Official site</dt><dd><a href="javascript:void(0)">x</a></dd>') is None


def test_listings_skip_guides_and_the_sites_own_words():
    [lead] = listings(json.dumps([ROW, GUIDE, None]))
    assert lead['study_levels'] == ['master', 'doctoral']
    assert 'The site wrote this.' not in lead.values()


@pytest.mark.parametrize('payload', ['{}', '[]', '[null]'])
def test_a_changed_index_is_an_error_not_an_empty_result(payload):
    with pytest.raises(ValueError):
        listings(payload)


def test_a_lead_says_whether_we_can_use_it():
    fetch, _ = site()
    key = url_key('https://www.grad.ubc.ca/a?x=1&y=2')
    [lead] = discover(fetch=fetch, registered=frozenset({key}))
    assert lead['host_approved'] and lead['already_candidate'] and lead['problem'] is None


def test_a_page_that_fails_does_not_lose_the_others():
    fetch, _ = site(page=FetchFailed('answered 500'))
    [lead] = discover(fetch=fetch)
    assert lead['official_url'] is None and lead['problem'] == 'answered 500'


def test_known_pages_are_not_read_again():
    fetch, asked = site()
    discover(fetch=fetch, known={f'{SITE}/scholarships/example/': 'https://a.example/'})
    assert f'{SITE}/scholarships/example/' not in asked


def test_access_rules_and_other_hosts_are_respected():
    fetch, asked = site(robots='User-agent: *\nDisallow: /scholarships/\n',
                        rows=(ROW, {**ROW, 'u': 'https://elsewhere.example/'}))
    assert all(lead['problem'] for lead in discover(fetch=fetch))
    assert len(asked) == 2


def test_an_address_with_a_curly_apostrophe_can_be_requested():
    [lead] = listings(json.dumps([{**ROW, 'u': '/scholarships/master\u2019s-award/'}]))
    assert lead['listing_url'] == f'{SITE}/scholarships/master%E2%80%99s-award/'


def test_progress_is_saved_before_the_run_ends():
    fetch, _ = site(rows=[{**ROW, 'u': f'/scholarships/{n}/'} for n in range(30)])
    saved = []
    discover(fetch=fetch, save=lambda leads: saved.append(len(leads)))
    assert saved == [25, 30]
