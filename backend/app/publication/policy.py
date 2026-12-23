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

POLICY_VERSION = "s01.publication.11"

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
)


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
