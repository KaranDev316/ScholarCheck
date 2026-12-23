"""The deterministic publication gate.

One pure function decides whether a candidate may become public. It enforces
the checks that must not depend on a model's judgement: the report must belong
to this exact revision and policy version, every claim must cite a retained
snapshot from an approved provider, every excerpt and every displayed passage
must still occur in that snapshot, every evidence entry must be covered, and
every stated amount must appear in the passage that backs it.

The report also carries the candidate's material-fact table. The gate requires a
fact for every decision-critical field, re-checks each fact's own reading against
the snapshot it names, refuses a fact the record contradicts, and counts a fact
as covered only when a supported check quotes one of its spans. A record
therefore cannot display an amount, a currency, a route or an intake that its
fact table does not state, and cannot state one its pages do not back.

A failed check produces a ``hold`` (evidence is missing, unclear or
inconsistent) or a ``reject`` (identity, source or citation is invalid). Either
way no record becomes public: ``store.publish`` raises before writing. A
candidate with an open review finding is always held, even if its report claims
support for every entry, so a known discrepancy cannot be papered over.

The findings come from a ``FindingsRegister`` the caller must supply: the
parameter has no default, and ``store.publish`` reads the register from disk
itself rather than accepting one. A publisher therefore cannot omit the findings
it does not like.

Nothing here can be satisfied by a confidence score or by a person's approval.
"""

from collections.abc import Mapping, Sequence
from decimal import Decimal
import re
from app.publication.values import amount_in_text, contradiction, same_amount, value_in_text

from app.domain.enums import FundingRelationship, PublicationAssurance
from app.domain.hashing import content_hash
from app.domain.models import VARIES, Evidence, Opportunity
from app.models.public import COUNTRIES
from app.publication.contracts import (
    CheckResult,
    ClaimCheck,
    DecisionType,
    PublicationDecision,
    SourceSnapshot,
    ValidationReport,
)
from app.publication.facts import (
    FactState,
    MaterialFact,
    MaterialFactKind,
    MaterialFacts,
    not_applicable,
    required_fact_keys,
    programme_value,
    subject,
)
from app.publication.policy import (
    APPROVED_SOURCE_HOSTS,
    POLICY_VERSION,
    is_approved_source,
    source_host,
)
from app.publication.register import FindingsRegister
from app.publication.semantics import semantic_problems


class PublicationBlocked(Exception):
    """Raised when a candidate may not become public; carries the decision."""

    def __init__(self, decision: PublicationDecision) -> None:
        self.decision = decision
        super().__init__(f"{decision.decision.value}: {'; '.join(decision.reasons)}")


def normalise(text: str) -> str:
    """Collapse whitespace runs so layout differences do not fake a match."""

    return " ".join(text.split())


def excerpt_in_text(text: str, excerpt: str) -> bool:
    """Exact wording match after whitespace collapsing; no fuzzy tolerance."""

    return normalise(excerpt) in normalise(text)


def digits_only(text: str) -> str:
    """Keep digits only, so 24 067,80 and 24,067.80 compare alike."""

    return "".join(character for character in text if character.isdigit())


def _destination_problems(record: Opportunity, snapshots: Mapping[str, SourceSnapshot]) -> list[str]:
    """An award studied in several countries: the pages, not our list, must say so.

    ``programme`` claims carry the country to the evidence checker. A fixed list
    is also looked for by name, because one programme does not cite every country.
    """

    if len(record.destinations) == 1 and VARIES not in record.destinations:
        return []
    if VARIES in record.destinations and len(record.destinations) > 1:
        return ["destinations: list the countries or say that they vary, not both"]
    allowed = {*record.destinations, VARIES}
    problems = [
        f"programme:{p.id}: the source gives {COUNTRIES.get(p.country, p.country)} as the country of study, "
        "which the registered destinations do not"
        for p in record.programmes if p.country not in allowed
    ]
    text = " ".join(snapshot.body for snapshot in snapshots.values()).casefold()
    problems += [
        f"destinations: the source does not name {COUNTRIES.get(code, code)}"
        for code in record.destinations
        if code != VARIES and not re.search(rf"\b{re.escape(COUNTRIES.get(code, code).casefold())}\b", text)
    ]
    return problems


def evaluate(
    record: Opportunity,
    report: ValidationReport,
    snapshots: Mapping[str, SourceSnapshot],
    *,
    register: FindingsRegister,
    policy_version: str = POLICY_VERSION,
    approved_hosts: Sequence[str] = APPROVED_SOURCE_HOSTS,
) -> PublicationDecision:
    """Decide publish, hold or reject for one candidate revision.

    ``register`` is required and has no default: a candidate with a recorded
    finding is held whatever its report says, and a register that could not be
    read holds everything.
    """

    rejected: list[str] = []
    held: list[str] = list(register.holds(record))
    held.extend(_destination_problems(record, snapshots))

    if report.opportunity_id != record.id:
        rejected.append(f"report is for {report.opportunity_id}, not {record.id}")
    if report.content_hash != content_hash(record):
        rejected.append("report was written for a different revision of the record")
    if report.policy_version != policy_version:
        held.append(
            f"report was produced under policy {report.policy_version}; "
            f"the gate runs {policy_version}"
        )

    if report.facts_hash != report.facts.fingerprint:
        held.append("report material facts changed after checking")
    referenced = {c.snapshot_id for c in report.checks} | {r.snapshot_id for f in report.facts.facts for r in f.readings}
    for identifier in referenced:
        snapshot = snapshots.get(identifier)
        if snapshot is not None:
            if report.snapshot_hashes.get(identifier) != snapshot.fingerprint:
                held.append(f"{identifier}: report does not bind this exact snapshot")
            if snapshot.response_status != 200:
                held.append(f"{identifier}: source fetch did not succeed")
            if report.checked_at < snapshot.retrieved_at:
                held.append(f"{identifier}: check predates retrieval")
    evidence_by_id = {entry.id: entry for entry in record.evidence}
    covered: dict[str, SourceSnapshot] = {}
    excerpts_by_claim: dict[tuple[str, str | None], str] = {}
    cited: set[str] = set()
    hosts = tuple(approved_hosts)
    for url in record.links.model_dump().values():
        if not is_approved_source(url, hosts):
            held.append("official action link is not on an approved provider host")
    subjects = _subjects_on_record(record)

    for key in required_fact_keys(record):
        if report.facts.find(key) is None:
            held.append(f"{key}: the candidate records no material fact for this field")
    for fact in report.facts.facts:
        if fact.state is FactState.CONFLICTING:
            held.append(f"{fact.key}: conflicting material fact")
        if fact.subject not in subjects:
            rejected.append(
                f"{fact.key}: the record has no {fact.subject} to state a fact about"
            )
        else:
            fact_rejected, fact_held = _fact_problems(
                fact, snapshots, evidence_by_id, hosts
            )
            rejected.extend(fact_rejected)
            held.extend(fact_held)

    for check in report.checks:
        label = f"{check.claim} ({check.evidence_id})"
        snapshot = snapshots.get(check.snapshot_id)
        if snapshot is None:
            held.append(f"{label}: snapshot {check.snapshot_id} was not retained")
            continue
        if not is_approved_source(snapshot.url, hosts):
            rejected.append(
                f"{label}: {source_host(snapshot.url)} is not an approved provider"
            )

        evidence = evidence_by_id.get(check.evidence_id)
        if evidence is None:
            rejected.append(
                f"{label}: the report cites evidence that is not on the record"
            )
            continue
        if evidence.url != snapshot.url:
            held.append(f"{label}: the citation and its snapshot are different pages")
        else:
            covered[evidence.id] = snapshot
        if evidence.retrieved_at != snapshot.retrieved_at:
            held.append(f"{label}: the snapshot was retrieved at a different time")

        if check.result is not CheckResult.SUPPORTED:
            reason = f": {check.reason}" if check.reason else ""
            held.append(
                f"{label}: the evidence check returned {check.result.value}{reason}"
            )
        if not excerpt_in_text(snapshot.body, check.excerpt):
            held.append(f"{label}: the quoted excerpt is not in the retained snapshot")

        cited.add(check.evidence_id)
        claim = (check.evidence_id, check.fact)
        previous = excerpts_by_claim.get(claim)
        if check.fact is None and previous is not None and normalise(previous) != normalise(check.excerpt):
            held.append(f"{label}: two different excerpts cite one claim")
        else:
            excerpts_by_claim[claim] = check.excerpt
        held.extend(_verdict_problems(check, report.facts, record))

    for evidence in record.evidence:
        snapshot = covered.get(evidence.id)
        if evidence.id not in cited:
            held.append(f"{evidence.id}: no evidence check covers this claim")
        elif snapshot is not None and not excerpt_in_text(
            snapshot.body, evidence.passage
        ):
            held.append(f"{evidence.id}: the displayed passage is not in its snapshot")

    for component in record.funding_components:
        if component.amount is None:
            continue
        if not component.evidence_refs:
            held.append(f"{component.id}: an amount is stated without evidence")
            continue
        excerpts = [
            check.excerpt
            for check in report.checks
            if check.evidence_id in component.evidence_refs
        ]
        if not excerpts:
            held.append(f"{component.id}: no evidence check backs its amount")
        elif not any(amount_in_text(component.amount, excerpt) for excerpt in excerpts):
            held.append(
                f"{component.id}: the amount {component.amount:f} is not stated "
                "in the passage that backs it"
            )

    settled = {
        (check.fact, check.snapshot_id, check.evidence_id, normalise(check.excerpt))
        for check in report.checks
        if check.fact is not None and check.result is CheckResult.SUPPORTED
    }
    for fact in report.facts.stated:
        for reading in fact.readings:
            if (fact.key, reading.snapshot_id, reading.evidence_id, normalise(reading.excerpt)) not in settled:
                held.append(
                    f"{fact.key}: no supported check quotes the span from "
                    f"{reading.snapshot_id}"
                )
    held.extend(_record_fact_disagreements(record, report.facts))
    held.extend(_silence_problems(record, report))
    held.extend(_quoted_but_unstated(record, report.facts))
    held.extend(_qualifier_problems(record, report.facts, snapshots))
    held.extend(semantic_problems(record, report.facts, snapshots))

    if rejected:
        decision = DecisionType.REJECT
    elif held:
        decision = DecisionType.HOLD
    else:
        decision = DecisionType.PUBLISH

    return PublicationDecision(
        opportunity_id=record.id,
        decision=decision,
        assurance=(
            PublicationAssurance.SOURCE_CHECKED
            if decision is DecisionType.PUBLISH
            else PublicationAssurance.INSUFFICIENT_EVIDENCE
        ),
        policy_version=policy_version,
        checked_at=report.checked_at,
        snapshot_ids=tuple(
            sorted(
                {check.snapshot_id for check in report.checks}
                | {
                    reading.snapshot_id
                    for fact in report.facts.facts
                    for reading in fact.readings
                }
            )
        ),
        reasons=tuple(rejected + held),
    )


def _subjects_on_record(record: Opportunity) -> set[str]:
    """Every subject a fact may be about, so a fact cannot name a missing part."""

    names = {subject("record")}
    for programme in record.programmes:
        names.add(subject("programme", programme.id))
    for round_entry in record.rounds:
        names.add(subject("round", round_entry.id))
    for component in record.funding_components:
        names.add(subject("component", component.id))
    for rule in record.eligibility_rules:
        names.add(subject("rule", rule.id))
    return names


def _fact_problems(
    fact: MaterialFact,
    snapshots: Mapping[str, SourceSnapshot],
    evidence_by_id: Mapping[str, Evidence],
    hosts: Sequence[str],
) -> tuple[list[str], list[str]]:
    """Re-check a fact's own readings against the pages it names."""

    rejected: list[str] = []
    held: list[str] = []
    for reading in fact.readings:
        snapshot = snapshots.get(reading.snapshot_id)
        if snapshot is None:
            held.append(f"{fact.key}: snapshot {reading.snapshot_id} was not retained")
            continue
        if not is_approved_source(snapshot.url, hosts):
            rejected.append(
                f"{fact.key}: {source_host(snapshot.url)} is not an approved provider"
            )
        evidence = evidence_by_id.get(reading.evidence_id)
        if evidence is None:
            rejected.append(
                f"{fact.key}: the fact reads from evidence that is not on the record"
            )
            continue
        if evidence.url != snapshot.url:
            held.append(f"{fact.key}: the reading and its snapshot are different pages")
        if evidence.retrieved_at != snapshot.retrieved_at:
            held.append(f"{fact.key}: the snapshot was retrieved at a different time")
        if not excerpt_in_text(snapshot.body, reading.excerpt):
            held.append(f"{fact.key}: the quoted span is not in the retained snapshot")
    if fact.value is not None:
        judged = fact.kind in (MaterialFactKind.COVERAGE, MaterialFactKind.FUNDING_RELATIONSHIP)
        for reading in fact.readings:
            # Meaning is the evidence checker's to judge; its supported verdict is required either way.
            if judged and (against := contradiction(fact.kind.value, fact.value, reading.excerpt)):
                held.append(f"{fact.key}: {fact.value!r} is {against} by the span that carries it")
            elif not judged and not value_in_text(fact.kind.value, fact.value, reading.excerpt):
                held.append(f"{fact.key}: value {fact.value!r} is not stated in the span that carries it")
    return rejected, held


def _verdict_problems(
    check: ClaimCheck, facts: MaterialFacts, record: Opportunity
) -> list[str]:
    """A verdict must be about a stated fact and quote one of its spans."""

    if check.fact is None:
        if check.applies_to is not None:
            return [f"{check.claim}: applicability belongs to a material fact"]
        return []
    fact = facts.find(check.fact)
    if fact is None:
        return [f"{check.fact}: the report records no such material fact"]
    if fact.state is not FactState.STATED:
        return [f"{fact.key}: a {fact.state.value} fact has no claim to support"]
    problems: list[str] = []
    spans = [
        reading for reading in fact.readings if reading.snapshot_id == check.snapshot_id and reading.evidence_id == check.evidence_id
    ]
    if not spans:
        problems.append(
            f"{fact.key}: no reading of this fact comes from snapshot "
            f"{check.snapshot_id}"
        )
    elif not any(
        normalise(reading.excerpt) == normalise(check.excerpt) for reading in spans
    ):
        problems.append(f"{fact.key}: the verdict quotes a span this fact does not carry")
    problems.extend(_applicability_problems(check, record, facts))
    return problems


def _applicability_problems(check: ClaimCheck, record: Opportunity, facts: MaterialFacts) -> list[str]:
    """The claim a span was applied to must be one this record actually makes."""

    applies_to = check.applies_to
    if applies_to is None:
        return []
    problems: list[str] = []
    if applies_to.scholarship != record.scheme_name:
        problems.append(f"{check.fact}: applicability must name this scholarship")
    about = (check.fact or "").partition(".")[0]
    year = facts.find(f"{about}.rate_year")
    expected_year = year.value if year and year.state is FactState.STATED else None
    if applies_to.rate_year != expected_year:
        problems.append(f"{check.fact}: applicability rate year disagrees with the fact")
    route = next((r.route for r in record.rounds if about == f"round:{r.id}"), None)
    if applies_to.application_route != route:
        problems.append(f"{check.fact}: applicability route disagrees with the round")
    if applies_to.applicant_category and applies_to.applicant_category.casefold() not in check.excerpt.casefold():
        problems.append(f"{check.fact}: applicant category is not in the checked span")
    round_ids = {round_entry.id for round_entry in record.rounds}
    levels = {programme.degree_level for programme in record.programmes}
    unknown = [round_id for round_id in applies_to.rounds if round_id not in round_ids]
    if unknown:
        problems.append(
            f"{check.claim}: the verdict places the quote in round {unknown[0]}, "
            "which the record does not have"
        )
    if applies_to.degree_level is not None and applies_to.degree_level not in levels:
        problems.append(
            f"{check.claim}: the verdict places the quote at "
            f"{applies_to.degree_level.value}, which the record does not offer"
        )
    about = (check.fact or "").partition(".")[0]
    if about.startswith("round:"):
        own = about.split(":", 1)[1]
        if own not in applies_to.rounds:
            problems.append(
                f"{check.fact}: the quote is applied to "
                f"{', '.join(applies_to.rounds)} but states a fact about {own}"
            )
    return problems


def _displayed_facts(record: Opportunity) -> dict[str, str]:
    """The fields the record itself displays, keyed the way facts are keyed."""

    displayed: dict[str, str] = {"record.summary": record.summary}
    for programme in record.programmes:
        displayed[f"programme:{programme.id}.programme"] = programme_value(programme)
    for component in record.funding_components:
        prefix = subject("component", component.id)
        if component.description:
            displayed[f"{prefix}.description"] = component.description
        if component.conditions:
            displayed[f"{prefix}.conditions"] = "\n".join(component.conditions)
        if component.amount is not None:
            displayed[
                f"{prefix}.{MaterialFactKind.AMOUNT.value}"
            ] = f"{component.amount:f}"
        if component.period is not None:
            displayed[f"{prefix}.period"] = component.period
        if component.currency is not None:
            displayed[f"{prefix}.{MaterialFactKind.CURRENCY.value}"] = component.currency
        if component.relationship is not FundingRelationship.NOT_STATED:
            displayed[
                f"{prefix}.{MaterialFactKind.FUNDING_RELATIONSHIP.value}"
            ] = component.relationship.value
    for round_entry in record.rounds:
        prefix = subject("round", round_entry.id)
        displayed[f"{prefix}.label"] = round_entry.label
        if round_entry.intake is not None:
            displayed[f"{prefix}.{MaterialFactKind.INTAKE.value}"] = round_entry.intake
        if round_entry.route is not None:
            displayed[
                f"{prefix}.{MaterialFactKind.APPLICATION_ROUTE.value}"
            ] = round_entry.route
    for rule in record.eligibility_rules:
        displayed[f"rule:{rule.id}.eligibility_restriction"] = rule.requirement
    return displayed


def _record_fact_disagreements(record: Opportunity, facts: MaterialFacts) -> list[str]:
    """Whatever the record displays must be what its fact table states."""

    held: list[str] = []
    for key, shown in _displayed_facts(record).items():
        fact = facts.find(key)
        if fact is None:
            continue  # already held as a missing required fact
        if fact.state is not FactState.STATED:
            held.append(
                f"{key}: the record shows {shown!r} but the fact is {fact.state.value}"
            )
        elif not _same_reading(key, shown, fact.value or ""):
            held.append(
                f"{key}: the record shows {shown!r} but the fact states {fact.value!r}"
            )
    return held


def _same_reading(key: str, shown: str, stated: str) -> bool:
    """Compare a displayed value with a fact's value the way each field is read."""

    if key.endswith(f".{MaterialFactKind.AMOUNT.value}"):
        return same_amount(shown, stated)
    return normalise(shown.replace("_", " ")) == normalise(stated.replace("_", " "))


MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
         r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
DATE = re.compile(rf"\b(?:\d{{1,2}}(?:st|nd|rd|th)?(?: of)? {MONTH}|{MONTH} \d{{1,2}}(?:st|nd|rd|th)?)\b(?:,? \d{{4}})?", re.I)
# A date only counts as a missed deadline when the same clause calls it one.
DUE_DATE = re.compile(rf"(?:deadlines?|clos(?:e|es|ing)(?: date)?|\bdue|submit\w*(?: \w+){{0,4}} by|apply by)\b[^.;\n]{{0,40}}?(?P<date>{DATE.pattern})", re.I)
MONEY = re.compile(r"(?:[$€£]\s?|\b(?:CAD|AUD|EUR|USD|CA\$|A\$)\s?\$?)(\d[\d, ]*(?:\.\d{2})?)|(\d[\d,. ]*)\s?(?:€|euros?\b|EUR\b)", re.I)
QUALIFIER = re.compile(r"\b(up to|at least|minimum(?: of)?|maximum(?: of)?|from|approximately|approx\.?|about|between|starting at)\s*(?:[A-Z]{0,3}\s?[$€£]?\s?)?$", re.I)


def _silence_problems(record: Opportunity, report: ValidationReport) -> list[str]:
    """"Not stated" is a claim about the source, so it needs its own check."""

    held: list[str] = []
    answers = {entry.fact: entry for entry in report.omissions if entry.fact is not None}
    stated = {fact.key for fact in report.facts.facts if fact.state is FactState.STATED}
    costs = {f"component:{c.id}" for c in record.funding_components if c.kind.value == 'upfront_cost'}
    partial = {f"component:{c.id}" for c in record.funding_components
               if c.kind.value == "living_support" and c.status.value == "partial"}
    for fact in report.facts.unspecified:
        if not_applicable(fact.subject, fact.kind.value, stated, partial, costs):
            continue
        answer = answers.get(fact.key)
        if answer is None:
            held.append(f"{fact.key}: no check confirms that the source does not state this")
        elif answer.stated:
            held.append(f"{fact.key}: marked not stated, but the source states it: "
                        f"{answer.detail or answer.excerpt or 'see source'}")
    held.extend(f"the record leaves out something material: {entry.detail}"
                for entry in report.omissions if entry.fact is None and entry.stated)
    return held


def _quoted_but_unstated(record: Opportunity, facts: MaterialFacts) -> list[str]:
    """A span the record itself quotes may not hold the value it calls unstated."""

    held: list[str] = []
    stated_dates = {normalise(f.value or "").casefold() for f in facts.stated
                    if f.kind is MaterialFactKind.DEADLINE}
    for round_entry in record.rounds:
        prefix = subject("round", round_entry.id)
        deadline = facts.find(f"{prefix}.deadline")
        if deadline is None or deadline.state is not FactState.UNSPECIFIED:
            continue
        for kind in ("label", "intake", "application_route"):
            fact = facts.find(f"{prefix}.{kind}")
            dates = {m.group("date") for span in (fact.excerpts if fact else ()) for m in DUE_DATE.finditer(span)}
            loose = [d for d in dates if not any(normalise(d).casefold() in s for s in stated_dates)]
            if loose:
                held.append(f"{prefix}.deadline: marked not stated, but the quoted source line gives {sorted(loose)[0]}")
                break
    for component in record.funding_components:
        prefix = subject("component", component.id)
        amount = facts.find(f"{prefix}.amount")
        description = component.description or ""
        if amount is not None and amount.state is FactState.UNSPECIFIED:
            shown = facts.find(f"{prefix}.description")
            figures = {digits_only(m.group()) for span in (shown.excerpts if shown else ()) for m in MONEY.finditer(span)}
            # A line may price another benefit: "$44,293 stipend, relocation allowance".
            figures -= {digits_only(str(c.amount)) for c in record.funding_components if c.amount is not None}
            figures -= {digits_only(m.group()) for c in record.funding_components if c.id != component.id for m in MONEY.finditer(c.description or "")}
            if len(figures) == 1 and not next(iter(figures)) in digits_only(description):
                held.append(f"{prefix}.amount: marked not stated, but the quoted source line gives one figure")
        elif component.amount is not None and amount is not None:
            for span in amount.excerpts:
                for match in re.finditer(r"\d[\d, ]*(?:\.\d{1,2})?", span):
                    found = QUALIFIER.search(span[:match.start()])
                    if (found and amount_in_text(component.amount, match.group().strip(" ,"))
                            and found.group(1).split()[0].casefold() not in description.casefold()):
                        held.append(f"{prefix}.amount: the source says \"{found.group(1)}\" this figure; "
                                    "the description must say so")
    return list(dict.fromkeys(held))


MAX_TABLE_ROWS = 12
ALL_AMOUNTS = re.compile(r"\b(?:all (?:the )?(?:amounts|figures|values)|tous les montants)\b", re.I)


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.split("|")]


def _beside_amount(kind: str, value: str, fact: MaterialFact | None, amount, line: str,
                   snapshots: Mapping[str, SourceSnapshot]) -> bool:
    """Whether ``value`` belongs to the amount on ``line``.

    It does when it is on the same line. In a table it may instead be the header
    of the amount's own column (period), or a note (currency, year) that touches
    the table or says it covers all amounts on the page. Anything else could belong to another figure, so it does not count.
    """

    if value_in_text(kind, value, line):
        return True
    if fact is None or "|" not in line:
        return False
    if kind == "rate_year" and re.search(r"\b20\d{2}\b", line):
        return False
    column = next((i for i, cell in enumerate(_cells(line)) if amount_in_text(amount, cell)), None)
    for reading in fact.readings:
        snapshot = snapshots.get(reading.snapshot_id)
        if kind != "period" and any(ALL_AMOUNTS.search(row) and value_in_text(kind, value, row) for row in reading.excerpt.split("\n")):
            return snapshot is not None and line in snapshot.body
        body = [row for row in snapshot.body.split("\n") if row.strip()] if snapshot else []
        cited = {row.strip() for row in reading.excerpt.split("\n")}
        for at in (i for i, row in enumerate(body) if row.strip() == line.strip()):
            top, bottom = at, at
            while top > 0 and "|" in body[top - 1]:
                top -= 1
            while bottom + 1 < len(body) and "|" in body[bottom + 1]:
                bottom += 1
            if kind == "period":
                header = _cells(body[top])
                if (top < at and body[top].strip() in cited and not MONEY.search(body[top]) and column is not None
                        and len(header) == len(_cells(line)) and value_in_text(kind, value, header[column])):
                    return True
            elif bottom - top < MAX_TABLE_ROWS:
                for near in (top - 1, bottom + 1):
                    if (0 <= near < len(body) and body[near].strip() in cited and not MONEY.search(body[near])
                            and value_in_text(kind, value, body[near])):
                        return True
    return False


def _qualifier_problems(record: Opportunity, facts: MaterialFacts, snapshots: Mapping[str, SourceSnapshot]) -> list[str]:
    held = []
    for component in record.funding_components:
        prefix = f"component:{component.id}"
        amount = facts.find(f"{prefix}.amount")
        year = facts.find(f"{prefix}.rate_year")
        coverage = facts.find(f"{prefix}.coverage")
        if coverage and coverage.state is FactState.STATED:
            expected = {"tuition": "full tuition", "living_support": "living costs", "travel": "flights"}.get(component.kind.value)
            if coverage.value != expected or component.status.value != 'specified':
                held.append(f"{prefix}: coverage disagrees with component kind or partial status")
            if component.relationship.value in {'loan', 'employment', 'not_stated'}:
                held.append(f"{prefix}: funding coverage cannot be inferred from this relationship")
        if component.period and re.search(r'\b20\d{2}\b', component.period):
            if not year or year.state is not FactState.STATED or year.value not in component.period:
                held.append(f"{prefix}: displayed rate year lacks a stated year fact")
        if component.amount is not None and amount and amount.state is FactState.STATED:
            for reading in amount.readings:
                lines = [line for line in reading.excerpt.splitlines() if amount_in_text(component.amount, line)]
                if (not year or year.state is not FactState.STATED) and any(re.search(r'\b20\d{2}\b', line) for line in lines):
                    held.append(f"{prefix}: source amount has a year but the fact leaves it unspecified")
                wanted = [(kind, value) for kind, value in (
                    ("currency", component.currency), ("period", component.period),
                    ("rate_year", year.value if year and year.state is FactState.STATED else None)) if value]
                if not any(all(_beside_amount(kind, value, facts.find(f"{prefix}.{kind}"), component.amount, line, snapshots)
                               for kind, value in wanted) for line in lines):
                    held.append(f"{prefix}: amount, currency, period and rate year are not associated in one source row or table")
    for round_entry in record.rounds:
        deadline = facts.find(f"round:{round_entry.id}.deadline")
        stage = facts.find(f"round:{round_entry.id}.stage")
        if deadline and deadline.state is FactState.STATED and (not stage or stage.state is not FactState.STATED):
            held.append(f"round:{round_entry.id}: deadline has no supported stage")
    return held
