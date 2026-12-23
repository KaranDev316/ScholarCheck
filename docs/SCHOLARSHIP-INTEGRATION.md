# Government scholarship integration: 23 December 2026

Branch `feature/scholarship-integration`. Input: 254 schemes in `scholarships_combined.json` (not committed).
Every entry's outcome, source and reason: [`scholarship-integration-ledger.csv`](scholarship-integration-ledger.csv).

**Nothing from this list is published, and nobody has to approve anything.** Verified records are published
automatically once the reliability evaluation has passed (`PUBLICATION-POLICY.md`). Three evaluations on 24
December 2026 **failed** ([`EXTRACTION-BENCHMARK.md`](EXTRACTION-BENCHMARK.md)), so the release is closed. No unseen
set is ready: the current listings are nearly used up, so a further evaluation first needs listings from more providers.

| Outcome | Entries |
|---|---|
| Verified, waiting for the release | 38 |
| Held with a reason and a date for the next attempt | 26 |
| Official page found by automatic recovery, waiting to be read | 6 |
| Source could not be used; next automatic visit is scheduled | 115 |
| DAAD, reserved for the held-out evaluation | 11 |
| Already in the catalogue | 2 |
| Out of scope: not a bachelor's, master's or doctoral award | 56 |

## What the old checker let through

All 61 proposals that it passed were compared with their pages. Verdicts and today's decisions:
[`audit-20261223.json`](../content/benchmark/audit-20261223.json).

| Verdict on the old result | Proposals | Now verified | Now held |
|---|---|---|---|
| A student would have been misled | 23 | 14 | 9 |
| A study level was inferred, not printed | 6 | 0 | 6 |
| Right | 32 | 24 | 8 |

- The 14 are verified because the wrong line is now shown correctly: cover, currency, dates, status. Each was read again.
- Of the 8 right ones now held, 6 have pages that never say what the award pays, 1 left out a duty to return home, and
  1 (Danish Government Scholarships) names its level only indirectly and may be held without need.
- These pages shaped the rules, so this table says nothing about pages the system has not seen.

## Final check before publication, 24 December 2026

The 14 records whose first version was misleading were read in full against their saved pages. The other 24 waiting
records were read for the same faults, without a new comparison with their pages. For all 38, and for the 31 catalogue
records, it was checked that the record says who may apply. No model was used.

| Record | Decision | Reason |
|---|---|---|
| `nsf-graduate-research-fellowship-program` | Do not publish | Only US citizens, nationals and permanent residents may apply ([NSF 26-526](https://www.nsf.gov/funding/opportunities/grfp-nsf-graduate-research-fellowship-program/nsf26-526/solicitation)); the pages held do not say so. The record also asks for a graduate student, while final-year undergraduates may apply. |
| `commonwealth-distance-learning-scholarships` | Do not publish | The main amount is £1,378 per month, which is paid only during a residential stay in the UK. The page held is written for universities. |
| `queen-elizabeth-commonwealth-scholarships` | Do not publish | The provider's FAQ asks for citizenship of, or refugee status in, a Commonwealth country, and study outside the home country. The page held does not say so. Found by a search; the FAQ itself was not read. |
| `adelaide-research-scholarships`, `boell-international-scholarship`, `kaad-programme-2` | Fix first | Findings of the current rules, see the catalogue. |
| `utoronto-connaught-doctoral`, `utoronto-sandra-irving` | Fix first | The current gate refuses them; found only when publishing. |
| The other 35 waiting and 26 catalogue records | Published in the local test database | |

**Published locally:** the owner approved 63 records as a one-time exception; the gate refused two, so 61 are public in the
local database `integration` (35 `operator_approved`, 26 `imported`), each with a date for its next check. The API returns
exactly these 61. The automatic release stays closed. Nothing was deployed.

**Before going live:** `publish-catalogue` would also load Adelaide, Böll and KAAD Programme 2, because it runs the gate
but not the independent reading. Fix or remove these files first. The 35 are only in the local database, not yet in
`content/catalogue`.

**Gap in the checks:** two of the three passed every rule because the page that was read leaves out who may apply, and
nothing asks whether that is missing. A rule for it is still to be written.

## The 127 sources that could not be used

`content/backlog.json` holds them, with five entries first marked as possible duplicates. None of the five is one:
they are different or broader schemes. Without a model, 121 were visited; DAAD was left out.

| Result | Awards | Next visit |
|---|---|---|
| Page with award, level and benefit found | 6 | read next |
| No answer, or an invalid certificate | 34 | 7 days |
| Automated reading refused; respected | 25 | 90 days |
| Page no longer exists | 22 | 30 days |
| No text without scripts | 18 | 30 days |
| Pages read do not state the terms | 16 | 30 days |

The first version accepted a Colombian award from a PDF on a South African university's site. A page now counts only on
the provider's own site; there is a regression test.

## Awards studied in several countries

Decided on 23 December 2026: bachelor's, master's and doctoral awards with several or variable destinations are in
scope. Exchange-only and other non-degree awards are not. The 48 entries without one destination country were then
reviewed one by one: 9 registered, 14 out of scope, 25 for manual review.

- Registered: Erasmus Mundus Joint Masters, Joint Japan/World Bank, Queen Elizabeth Commonwealth, Marie
  Skłodowska-Curie Doctoral Networks, PTDF Overseas, Beca Generación del Bicentenario, Doctorado Becas Chile, Beca
  Carlos Quijano and Quad Fellowship. The Quad page says study is in the United States, so it has one destination.
- PTDF, Bicentenario and Becas Chile describe rounds that have closed.
- Becas Chile is blocked: its benefits are only in a PDF whose host does not permit
  automated reading.
- **A fixed list** is stored country by country and found under each country in the filter. The gate holds the record
  unless the page names every country.
- **A destination that varies** is stored as `XX`, a code ISO reserves for private use. It is shown and filtered as
  "Multiple countries"; no country is guessed. The checker must find support for it on the page.
- Records with one country are checked, and the models asked, exactly as before by this change.

## The 35 held records, rerun

The holds came mostly from our own clean-up code. It deleted a correct answer when the quoted line lacked a phrase from
a short, mostly English list; the checker then refused the blank. Policy `s01.publication.12` changes this:

- Code refuses a cover or grant answer only when the clause about that same benefit contradicts it.
- Wording or a language the code does not recognise is kept, with its quote, for the checker to judge by meaning.
- A stated limit turns "covered" into "partly covered"; it no longer deletes the answer.

**The tradeoff:** for unrecognised wording the checker model is now the only automatic check. It can be wrong.

| | Before | After |
|---|---|---|
| Disputed blanks made by code | 57 | 0 |
| Disputed blanks made by the model | 9 | 0 |
| Held | 35 | 1 (Camões), plus PEC-PG blocked by a finding |

"After" is each record's last attempt. The rerun, with Quad and Beca 18, took 44 extractor and 80 checker calls and cost
$0.93 by account balance.

**Wrong proposals that passed, found only by comparing each with its page:**

| Record | Error | Now |
|---|---|---|
| Qatar | doctoral level missing | corrected, rerun |
| Carlos Quijano | Uruguayan pesos shown as "$" | rule added, rerun |
| Commonwealth Distance Learning | "mid-March" without its year | rule added, rerun |
| NSF GRFP | $37,000 stipend deleted by our code | code fixed, rerun |
| Open Doors | a later interview step shown as the deadline | display fixed |
| PEC-PG | one-way ticket shown as flights covered; passed again after the rule was added | blocked |
| Beca 18 | tuition limited to levelling | blocked |

**Camões** is held because its amounts cannot be tied to a currency and period in one table row, and the checker rejects
its nationality rule.

## Changes

| File | Change |
|---|---|
| `content/candidates.json` | 65 candidates added |
| `backend/app/publication/policy.py` | their official hosts approved; policy `s01.publication.12` |
| `backend/app/models/public.py` | country names for the new destinations |
| `backend/app/ingest/queue.py`, `storage/schema.sql` | a candidate may list several countries (new column, empty by default) |
| `backend/app/publication/gates.py`, `checklist.py`, `model_pass.py` | the page must support several or varying destinations |
| `backend/app/api/opportunities.py`, `frontend/src/` | an award is found under each of its countries |
| `backend/app/publication/values.py`, `tidy.py`, `semantics.py`, `gates.py`, `checklist.py` | the clean-up change above |
| `content/publication/first-pass-review.json` | open findings on three queued candidates |
| `backend/tests/test_unfamiliar_wording.py`, `tests/data/removed_answers.json` | regression tests, including all 57 cases |
| `docs/` | this report and the ledger |

DAAD (11 entries) redirects to an interim site after a cyberattack. That site belongs to the held-out evaluation
cohort, so it was not used.

## Looking at the waiting records (optional)

They are in an isolated PostgreSQL cluster in the worktree's ignored `var/`, so a fresh clone does not have them.
From the worktree root, with `OPERATOR_TOKEN` set to 24 or more random characters:

```bash
/opt/homebrew/opt/postgresql@17/bin/pg_ctl -D var/pg-integration -l var/pg-integration.log -o '-h 127.0.0.1 -p 55439 -k /tmp' start
cd backend && DATABASE_URL=postgresql://scholar@127.0.0.1:55439/integration FRONTEND_DIST=../frontend/dist \
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8147
```

Open `http://127.0.0.1:8147/#operations`. Published records reach the repository through `app.manage export-catalogue`.
