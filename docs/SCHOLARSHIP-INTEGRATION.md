# Government scholarship integration: 23 December 2026

Branch `feature/scholarship-integration`. Input: 254 schemes in `scholarships_combined.json` (not committed).
Every entry's outcome, source and reason: [`scholarship-integration-ledger.csv`](scholarship-integration-ledger.csv).

**Nothing is published.** The list's own amounts, dates and coverage were not copied into any record. A record is
read from an official page, must pass the evidence gate, and then waits for an operator.

| Outcome | Entries |
|---|---|
| Passed the gate, waiting for operator approval | 25 |
| Passed the gate but wrong; do not approve (`beca-18`) | 1 |
| Held by the gate | 30 |
| Already in the catalogue | 2 |
| Possible duplicate of another entry in the list | 5 |
| Cannot be represented (not degree study, or no single destination country) | 89 |
| Manual review: official page blocked, unreadable, or without the terms | 102 |

## Before approving

Each of the 26 passing records was read by an assistant; selected figures, dates and restrictions were compared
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

24 of the 30 holds include the same fault: the extractor leaves a benefit's `coverage` blank although the page states
it, and the checker refuses the blank. Affected: Chevening, three Commonwealth awards, Stipendium Hungaricum,
Australia Awards and others. This is an extraction fault, not missing evidence. It was left alone because the
pipeline is being changed on `b05-launch-catalogue`. Holds were not rerun in the hope of a different answer.

## Changes

| File | Change |
|---|---|
| `content/candidates.json` | 56 candidates added |
| `backend/app/publication/policy.py` | their official hosts approved; no gate rule changed |
| `backend/app/models/public.py` | country names for the new destinations |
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
