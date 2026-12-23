"""Is a changed page a changed scholarship?

Official pages change constantly for reasons that do not matter: a banner, a
staff name, a related-links box. Re-extracting each time would cost model calls
and produce revisions that say nothing new. A change is immaterial only when
every passage the published record relies on is still on the page word for word
AND no added or removed line mentions a date, a figure or an eligibility or
availability term. Anything else goes through extraction, checking and the gate.
"""

import difflib
import re
from collections.abc import Iterable

from app.publication.contracts import SourceSnapshot
from app.publication.gates import excerpt_in_text

MATERIAL = re.compile(
    r"\d|%|[$€£]|\b(?:january|february|march|april|may|june|july|august|september|october|november|december|"
    r"clos(?:e|es|ed|ing)|open(?:s|ed|ing)?|deadlines?|due|suspend\w*|paused?|cancel\w*|discontinu\w*|withdrawn|"
    r"no longer|not (?:be )?(?:offered|available|accept\w*)|unavailable|eligib\w*|ineligib\w*|must|require\w*|only|"
    r"citizen\w*|resident\w*|nationalit\w*|domestic|international|enrol\w*|admission|degree|master\w*|doctora\w*|phd|"
    r"bachelor\w*|undergraduate|postgraduate|graduate|stipend|tuition|fees?|allowance|award\w*|scholarship\w*|"
    r"fellowship\w*|fund\w*|grant\w*|renew\w*|exclud\w*|except\w*)\b", re.I)


def changed_lines(old: str, new: str) -> list[str]:
    """Lines added or removed, marked ``+`` or ``-``; reordering alone is not a change."""

    difference = difflib.ndiff(sorted(set(old.splitlines())), sorted(set(new.splitlines())))
    return [line for line in difference if line[:2] in ('+ ', '- ')]


def is_material(old: SourceSnapshot, new: SourceSnapshot, passages: Iterable[str]) -> bool:
    if any(excerpt_in_text(old.body, p) and not excerpt_in_text(new.body, p) for p in passages):
        return True
    return any(MATERIAL.search(line[2:]) for line in changed_lines(old.body, new.body))


__all__ = ['changed_lines', 'is_material']
