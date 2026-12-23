# Government scholarship integration: 23 December 2026

Branch `feature/scholarship-integration`. Input: 254 schemes in `scholarships_combined.json` (not committed).
Every entry's outcome, source and reason: [`scholarship-integration-ledger.csv`](scholarship-integration-ledger.csv).

**Nothing is published.** The list's own amounts, dates and coverage were not copied into any record. A record is
read from an official page, must pass the evidence gate, and then waits for an operator.

| Outcome | Entries |
|---|---|
| Passed the gate, waiting for operator approval | 61 |
| Wrong or incomplete, blocked by a recorded finding (`beca-18`, `pec-pg-brazil-graduate-agreement-programme`, `anid-becas-chile`) | 3 |
| Held by the gate (`camoes-institute-scholarships`) | 1 |
| Already in the catalogue | 2 |
| Possible duplicate of another entry in the list | 5 |
| Out of scope: not a bachelor's, master's or doctoral award | 55 |
| Manual review: official page blocked, unreadable, or without the terms | 127 |

## Awards studied in several countries

Decided on 23 December 2026: bachelor's, master's and doctoral awards with several or variable destinations are in
scope. Exchange-only and other non-degree awards are not. The 48 entries without one destination country were then
reviewed one by one: 9 registered, 14 out of scope, 25 for manual review.

- Registered: Erasmus Mundus Joint Masters, Joint Japan/World Bank, Queen Elizabeth Commonwealth, Marie
  Skłodowska-Curie Doctoral Networks, PTDF Overseas, Beca Generación del Bicentenario, Doctorado Becas Chile, Beca
  Carlos Quijano and Quad Fellowship. The Quad page says study is in the United States, so it has one destination.
- PTDF, Bicentenario and Becas Chile describe rounds that have closed.
- Eight now wait for approval. Becas Chile is blocked: its benefits are only in a PDF whose host does not permit
  automated reading.
- **A fixed list** is stored country by country and found under each country in the filter. The gate holds the record
  unless the page names every country.
- **A destination that varies** is stored as `XX`, a code ISO reserves for private use. It is shown and filtered as
  "Multiple countries"; no country is guessed. The checker must find support for it on the page.
- Records with one country are checked, and the models asked, exactly as before by this change.

## Before approving

Each of the first 26 passing records was read by an assistant; selected figures, dates and restrictions were compared
with the retained page. That is not a full second check.

- **States what the award provides (11):** A*STAR Graduate, Estonia, Eiffel doctorate, GKS graduate, Master Mind,
  MEXT research students, NL, Poland My First Choice, SMART, VLIR-UOS, World in Serbia.
- **Page does not itemise the coverage (14), and the record says so:** Anders, Ernst Mach worldwide, Fulbright
  Foreign Student, GOI-IES, Hungarian Diaspora, KNB, Latvia, MIS, NRF master's, NRF doctoral, PTDF in-country,
  SCYP, TICA bilateral, TIPP. Accurate, but of limited use to a student.
- **`beca-18` is blocked.** The page prints "Pensión de estudios" and "Nivelación académica" on one line, so the
  record limits tuition to levelling courses. Another official source has to settle it.
- **Master Mind** copies the page's "€5.375 or €10.750" (a thousands point). Readers may take it for about five euros.
- **None is labelled fully funded.** The policy needs tuition, living costs and flights all stated on the page.
- **Closed rounds:** SCYP says it is closed; PTDF, NRF, MIS, Serbia and Estonia describe rounds that have ended.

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

**Accurate, with something to know before approving:**

- Türkiye Scholarships: the page does not say what the award pays, so the record is of little use.
- Eiffel: tuition is not covered; the record says so as a cost.
- Stipendium Hungaricum (both): living costs show as covered, but the stipend is only a contribution. The conditions of
  the master's record and the doctoral summary say so. Neither shows a deadline.
- NSF: amounts have no currency, because the page prints only "$".
- Quad: the page still shows a June 2022 deadline; both rounds are marked closed.
- Manaaki: one sentence reads like an internal note.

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

## Reviewing the waiting records

They are in an isolated PostgreSQL cluster in the worktree's ignored `var/`, so a fresh clone does not have them.
From the worktree root, with `OPERATOR_TOKEN` set to 24 or more random characters:

```bash
/opt/homebrew/opt/postgresql@17/bin/pg_ctl -D var/pg-integration -l var/pg-integration.log -o '-h 127.0.0.1 -p 55439 -k /tmp' start
cd backend && DATABASE_URL=postgresql://scholar@127.0.0.1:55439/integration FRONTEND_DIST=../frontend/dist \
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8147
```

Open `http://127.0.0.1:8147/#operations`. Approved records reach the repository through `app.manage export-catalogue`.
