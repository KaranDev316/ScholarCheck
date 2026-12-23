"""Official pages that an award's own page points to: guidelines, benefits, dates.

Only links whose words promise an answer are kept, so a page adds a handful of
addresses to its provenance and not its whole menu. Collection still applies
robots.txt, the approved hosts and the address checks to each one.
"""

import re
from collections.abc import Iterable
from html import unescape
from urllib.parse import urldefrag, urljoin, urlsplit

from pydantic import HttpUrl, ValidationError

from app.domain.models import DomainModel

MAX_LINKS = 25
ANCHOR = re.compile(r'<a\b[^>]*?\bhref\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>', re.I | re.S)
SCORES = (
    (4, re.compile(r'\bbenefit|\bfunding|\bcoverage|\bcovers?\b|\bvalue\b|\bstipend|\ballowance|\bfinancial (?:support|benefit)|\bbeneficios|\bbenef[íi]cios|\bwhat (?:is|does) (?:it )?(?:cover|include)', re.I)),
    (4, re.compile(r'\bguideline|\bcall for|\bcall text|\bannouncement|\bprospectus|\bhandbook|\bregulation|\brules\b|\bbases\b|\bconvocatoria|\bedital|\bterms and conditions', re.I)),
    (3, re.compile(r'\beligib|\brequirement|\bwho can apply|\brequisitos|\bcriteria', re.I)),
    (3, re.compile(r'\bhow to apply|\bapplication (?:process|procedure|period|dates?)|\bdeadlines?\b|\bkey dates|\btimeline|\bapply\b', re.I)),
    (2, re.compile(r'\bfaqs?\b|\bfrequently asked|\bscholarship|\bfellowship|\bbecas?\b|\bbourses?\b', re.I)),
)
USELESS = re.compile(r'\blog ?in|\bsign ?in|\bregister now|\bprivacy|\bcookie|\bcontact|\bnews\b|\bpress|\balumni|\bfacebook|\btwitter|\binstagram|\blinkedin|\byoutube|\bmailto|\bjobs?\b|\bcareers?\b|\bresults?\b|\bsitemap', re.I)
OTHER_FILES = re.compile(r'\.(?:docx?|xlsx?|pptx?|zip|jpe?g|png|gif|mp4|ics)$', re.I)


class PageLink(DomainModel):
    url: HttpUrl
    text: str


def _site(host: str) -> str:
    return '.'.join((host or '').removeprefix('www.').split('.')[-3:])


def score(text: str, url: str) -> int:
    words = f'{text} {re.sub(r"[-_/.]+", " ", urlsplit(url).path)}'
    return 0 if USELESS.search(words) or OTHER_FILES.search(urlsplit(url).path) else sum(n for n, p in SCORES if p.search(words))


def page_links(html: str, base: str, keep=None) -> tuple[PageLink, ...]:
    """Links on one page to the same site, best first, each address once."""

    keep = keep or (lambda text, url: score(text, url) > 0)
    found: dict[str, PageLink] = {}
    home = urldefrag(base)[0].rstrip('/')
    for href, inner in ANCHOR.findall(html):
        text = ' '.join(unescape(re.sub(r'<[^>]+>', ' ', inner)).split())[:200]
        url = urldefrag(urljoin(base, unescape(href.strip())))[0]
        split = urlsplit(url)
        if split.scheme != 'https' or _site(split.hostname) != _site(urlsplit(base).hostname) or url.rstrip('/') == home or url in found or not keep(text, url):
            continue
        try:
            found[url] = PageLink(url=url, text=text)
        except ValidationError:
            continue
    return tuple(found.values())


def rank_links(links: Iterable[PageLink], award: str) -> list[PageLink]:
    """Best first: links that promise an answer, then those that name the award."""

    words = {w for w in re.findall(r'\w{4,}', award.casefold())} - {'scholarship', 'scholarships', 'programme', 'program', 'fellowship', 'award'}
    def value(link):
        near = f'{link.text} {link.url.path}'.casefold()
        return score(link.text, str(link.url)) + 2 * sum(w in near for w in words)
    return [x for x in sorted(links, key=value, reverse=True) if value(x) >= 3][:6]


__all__ = ['MAX_LINKS', 'PageLink', 'page_links', 'rank_links', 'score']
