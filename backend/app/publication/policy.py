"""Named publication policy values.

``POLICY_VERSION`` identifies the exact gate implementation that produced a
report. Bump it whenever the checks change: a report written under another
version is re-checked rather than published.

The version moved to ``s01.publication.2`` when the gate began requiring the
candidate's material-fact table: a report now has to state what the source says
about each decision-critical field, back each statement with its own quoted span,
and agree with the values the record displays. A report written for
``s01.publication.1`` carries no fact table and is held rather than published.

``s01.publication.4`` closes the silence gap: every field called "not stated"
needs the checker's confirmation that the source is silent, a quoted span may not
contain the date or figure its record calls unstated, and a figure the source
qualifies ("up to") must keep its qualifier in the description.

``s01.publication.7`` adds ``semantics``: a quote must also mean what the claim
says about who is paid, on what condition, for which step and with what certainty.
``s01.publication.8`` also refuses a cost shown as a benefit and a nomination round
with another stage.
``s01.publication.9`` judges each half of a line that mixes a requirement with a
preference; refuses "awarded annually" as a payment period, a "recent" value as a
firm amount, a figure in words without its currency or period, an application
season shown as an intake and a missing master's level; and no longer asks whether
the source is silent about the currency, year or period of an amount it never gives.
``s01.publication.10`` refuses a benefit that says nothing.
``s01.publication.11`` no longer asks whether living costs are covered by an
allowance recorded as partial with no amount: the gate refuses that claim, so
neither answer could pass. The site shows such an allowance as partial.
``s01.publication.12`` leaves a cover or funding relationship stated in unfamiliar words,
or in another language, to the evidence checker, and reads "not" only within its clause.

The approved hosts are the official providers the regression fixtures and the
launch set cite. Government portals, universities and established scholarship
NGOs only (``ARCHITECTURE.md`` boundary 1). The list moves to configuration when
the collector exists; the gate already takes it as an argument so tests can
exercise a different set.

The old NSERC address now redirects to ``nserc-crsng.canada.ca``, so that is the
host the CGRS D record cites: a snapshot is retained under the URL it was
actually served from, and the gate refuses a citation and a snapshot that name
different pages.
"""

from collections.abc import Sequence
from urllib.parse import urlsplit

from pydantic import HttpUrl

POLICY_VERSION = "s01.publication.12"

APPROVED_SOURCE_HOSTS: tuple[str, ...] = (
    "nserc-crsng.canada.ca",
    "registraire.umontreal.ca",
    "esp.umontreal.ca",
    "rmit.edu.au",
    "sydney.edu.au",
    # Canada
    "www.grad.ubc.ca",
    "www.sgs.utoronto.ca",
    "www.mcgill.ca",
    "mccallmacbainscholars.org",
    "uwaterloo.ca",
    # Australia
    "www.deakin.edu.au",
    "www.monash.edu",
    "www.griffith.edu.au",
    "study.anu.edu.au",
    "scholarships.unimelb.edu.au",
    "adelaide.edu.au",
    "www.uwa.edu.au",
    "www.mq.edu.au",
    "scholarships.uq.edu.au",
    # Germany
    "www.kas.de",
    "www.boell.de",
    "www.kaad.de",
    "www.freiheit.org",
    "www.hss.de",
    # Government scholarship schemes: ministries, their agencies and host universities.
    # Exact hosts, not whole government domains.
    "www.studyaustralia.gov.au",
    "brussels.mfa.gov.az",
    "www.gov.br",
    "harno.ee",
    "www.campusfrance.org",
    "stipendiumhungaricum.hu",
    "diasporascholarship.hu",
    "hungaryhelps.gov.hu",
    "international.unej.ac.id",
    "hea.ie",
    "www.studyinjapan.go.jp",
    "www.viaa.gov.lv",
    "www.nzscholarships.govt.nz",
    "od.globaluni.ru",
    "kau.edu.sa",
    "prosveta.gov.rs",
    "www.niied.go.kr",
    "tica-thaigov.mfa.go.th",
    "www.turkiyeburslari.gov.tr",
    "www.chevening.org",
    "cscuk.fcdo.gov.uk",
    "foreign.fulbrightonline.org",
    "www.nsf.gov",
    "dowstem.us",
    "oead.at",
    "www.ares-ac.be",
    "www.studyinflanders.be",
    "www.vliruos.be",
    "www.agcid.gob.cl",
    "english.shanghai.gov.cn",
    "studyindenmark.dk",
    "www.ugc.edu.hk",
    "biasiswa.mohe.gov.my",
    "www.studyinnl.org",
    "scholarship.ptdf.gov.ng",
    "www.gob.pe",
    "nawa.gov.pl",
    "www.instituto-camoes.pt",
    "www.qatarfund.org.qa",
    "www.a-star.edu.sg",
    "www.nrf.ac.za",
    "www.sbfi.admin.ch",
    "erasmus-plus.ec.europa.eu",
    "marie-sklodowska-curie-actions.ec.europa.eu",
    "www.worldbank.org",
    "www.acu.ac.uk",
    "anid.cl",
    "www.gub.uy",
    "www.quadfellowship.org",
)


# Second-level domains that a country keeps for its public bodies and accredited
# universities. A page there is an official source without anyone adding its host.
# Only domains with a closed registration are listed: "go.co" is open to anyone.
_RESERVED = {
    'gov': 'uk au sg in za br cn tr pl ng ph my vn pk bd lk eg sa ae qa hk tw il ie it pt gr cz hu ro bg rs lt ua ge az am kz gh rw zm zw mw na et jm tt cy mt co bt py om kw bn',
    'gob': 'mx ar pe cl ec es gt sv hn pa do ve bo py uy', 'gouv': 'fr sn ci bj tg cm', 'govt': 'nz', 'go': 'jp kr th id ke tz ug',
    'ac': 'uk jp kr th nz za at be cn il in id ke tz ug rw lk', 'edu': 'au sg hk my cn tw in pk bd ng gh tr mx ar pe co ec br uy vn ph lb jo eg sa qa pl kw',
}
PUBLIC_BODIES = ('gov', 'edu', 'gc.ca', 'europa.eu', 'admin.ch', *(f'{name}.{country}' for name, countries in _RESERVED.items() for country in countries.split()))
# Hosts somebody confirmed for a provider. On any other official host the page itself has to name the provider.
CONFIRMED_HOSTS = APPROVED_SOURCE_HOSTS
# Sites of public award bodies that use an ordinary domain. The page still has to name the provider.
PROVIDER_SITES = (
    'adb.org', 'aecid.es', 'aefe.fr', 'amci.ma', 'ampeu.hr', 'australiaawardsafrica.org', 'australiaawardspacific.org', 'beneficiosestudiantiles.cl', 'britishcouncil.org',
    'campuschina.org', 'campusfrance.org', 'chinese.cn', 'cmepius.si', 'dzs.cz', 'education-in-russia.com', 'esteri.it', 'us.fulbrightonline.org', 'govmu.org',
    'hef.co.ke', 'icdf.org.tw', 'iky.gr', 'ireland.ie', 'isdb.org', 'jds-scholarship.org', 'mae.ro', 'mesrs.dz', 'mfa.gr', 'minedu.sk',
    'mineduc.cl', 'mon.bg', 'nsfas.org.za', 'oas.org', 'pau-au.africa', 'pmrf.in', 'scholarships.sk', 'si.se', 'stipendijos.lt',
    'studyin.cz', 'studyin.lt', 'taiwanembassy.org', 'tsls.com.fj',
)
APPROVED_SOURCE_HOSTS = tuple(dict.fromkeys([*APPROVED_SOURCE_HOSTS, *PUBLIC_BODIES, *PROVIDER_SITES]))


def source_host(url: HttpUrl | str) -> str:
    """The lower-case host of a source URL, without a trailing dot."""

    return (urlsplit(str(url)).hostname or "").lower().rstrip(".")


def is_approved_source(
    url: HttpUrl | str, approved_hosts: Sequence[str]
) -> bool:
    """True when the URL's host is, or is under, an approved provider domain."""

    host = source_host(url)
    return any(
        host == allowed or host.endswith(f".{allowed}") for allowed in approved_hosts
    )
