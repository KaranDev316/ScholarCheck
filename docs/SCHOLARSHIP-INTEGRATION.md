# Government scholarship integration: 23 December 2026

Branch `feature/scholarship-integration`. Input: 254 schemes in `scholarships_combined.json` (not committed).
Every entry's outcome, source and reason: [`scholarship-integration-ledger.csv`](scholarship-integration-ledger.csv).

**Nothing is published.** The list's own amounts, dates and coverage were not copied into any record. A record is
read from an official page, must pass the evidence gate, and then waits for an operator.

| Outcome | Entries |
|---|---|
| Passed the gate, waiting for operator approval | 27 |
| Passed the gate but wrong; do not approve (`beca-18`, `quad-fellowship`, `anid-becas-chile`) | 3 |
| Held by the gate | 35 |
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
- All nine were extracted and checked for $0.20. Four passed: Erasmus Mundus and Doctoral Networks agree with their
  pages; Quad and Becas Chile are misleading (see the ledger) and must not be approved. Five are held.
- **A fixed list** is stored country by country and found under each country in the filter. The gate holds the record
  unless the page names every country.
- **A destination that varies** is stored as `XX`, a code ISO reserves for private use. It is shown and filtered as
  "Multiple countries"; no country is guessed. The checker must find support for it on the page.
- Records with one country are checked, and the models asked, exactly as before, so the policy version is unchanged.

## Before approving

Each of the first 26 passing records was read by an assistant; selected figures, dates and restrictions were compared
with the retained page. That is not a full second check.

- **States what the award provides (11):** A*STAR Graduate, Estonia, Eiffel doctorate, GKS graduate, Master Mind,
  MEXT research students, NL, Poland My First Choice, SMART, VLIR-UOS, World in Serbia.
- **Page does not itemise the coverage (14), and the record says so:** Anders, Ernst Mach worldwide, Fulbright
  Foreign Student, GOI-IES, Hungarian Diaspora, KNB, Latvia, MIS, NRF master's, NRF doctoral, PTDF in-country,
  SCYP, TICA bilateral, TIPP. Accurate, but of limited use to a student.
- **`beca-18` is wrong.** The page prints "Pensión de estudios" and "Nivelación académica" on one line. The record
  limits tuition to levelling courses and shows the exam fee, a benefit, as an upfront cost. The gate missed both.
- **Master Mind** copies the page's "€5.375 or €10.750" (a thousands point). Readers may take it for about five euros.
- **None is labelled fully funded.** The policy needs tuition, living costs and flights all stated on the page.
- **Closed rounds:** SCYP says it is closed; PTDF, NRF, MIS, Serbia and Estonia describe rounds that have ended.

## Held records

Most holds are caused by our own code, not by the pages or the models. `tidy.py` withdraws an answer when the quoted
line does not contain a phrase from a short list in `values.py` (`value_in_text`). The checker then reads the page, sees
that the cost is covered, and refuses the blank. A repair is withdrawn the same way, so the record can never pass.

| Page says | Phrases accepted |
|---|---|
| "Fully-funded tuition fees" (Queen Elizabeth) | "full tuition", "100% tuition", "all tuition" and similar |
| "Economy class air travel" (World Bank), "Return flight tickets" (PTDF) | "airfare", "flights", "air ticket" |
| "Transporte internacional", "Matrícula pagada", "subvención" (Peru, Uruguay) | almost only English |

Measured on the last attempt of all 35 held records: 57 of 66 disputed blanks were made by the code and 9 by the model;
30 records are affected, and for 22 it is the only reason. The coverage fix in `570e7dc` was already merged when the
last five were held. The lists were left alone because that code belongs to the work on `b05-launch-catalogue`.

## Changes

| File | Change |
|---|---|
| `content/candidates.json` | 65 candidates added |
| `backend/app/publication/policy.py` | their official hosts approved; no gate rule changed |
| `backend/app/models/public.py` | country names for the new destinations |
| `backend/app/ingest/queue.py`, `storage/schema.sql` | a candidate may list several countries (new column, empty by default) |
| `backend/app/publication/gates.py`, `checklist.py`, `model_pass.py` | the page must support several or varying destinations |
| `backend/app/api/opportunities.py`, `frontend/src/` | an award is found under each of its countries |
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
