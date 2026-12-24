# ScholarCheck

ScholarCheck's first release will be a public, no-account website with a small
set of the best-evidenced scholarships. Visitors will browse and search,
filter by country, study level and funding type, inspect stated eligibility,
deadlines and the actual check date, open official provider/application links, and
share scholarship pages. A worker will then monitor one published scholarship
and safely update or hold changes. Automatic discovery follows proven
monitoring. The four current fixtures remain regression inputs, not a launch
quota. Claim-linked evidence and retained snapshots stay in the backend.

The [architecture](docs/ARCHITECTURE.md),
[publication policy](docs/PUBLICATION-POLICY.md), [roadmap](docs/ROADMAP.md)
and [S01 plan](docs/slices/S01/PLAN.md) describe the revised direction.

## Stack

| Layer | Choice |
|---|---|
| Frontend | React 19 + TypeScript (strict), Vite 8, Vitest + Testing Library |
| Backend | FastAPI, Python 3.12+ (this machine: 3.14) |
| Data | PostgreSQL with a repeatable fixture loader (S01 T04) |
| Planned pipeline | Source snapshots and validation for initial publication; then one-source scheduled monitoring |
| Deferred | Automatic discovery, personal assessments, saved items and accounts |

## Repository layout

```
docs/       ARCHITECTURE.md CONTEXT.md PRP.md ROADMAP.md PUBLICATION-POLICY.md slices/S01/
backend/    app/{api,collect,domain,models,publication,storage} tests/
frontend/   src/{pages} tests/
content/    opportunities/*.yaml (unverified regression fixtures, S01 T03)
            snapshots/*.json (retained official-source pages a passage must match)
            publication/first-pass-review.json (findings that hold a fixture)
```

## Run locally

Prerequisites: Node 20+, Python 3.12+, npm.

### Backend (port 8000)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
uvicorn app.main:app --reload --port 8000
```

- Health: <http://127.0.0.1:8000/api/health>
- API docs: <http://127.0.0.1:8000/api/docs>

### Load development fixtures

Start a local PostgreSQL server and create a disposable development database,
then run:

```bash
cd backend
export DATABASE_URL='postgresql://localhost/scholarcheck'
.venv/bin/python -m app.storage.load_seeds
```

The loader is repeatable and refuses to overwrite a source-checked record.
Fixtures remain unpublished. Every public opportunity endpoint reads only
published revisions, including in development. To publish the audited launch
records (CGRS D, the UdeM doctoral exemption and the Sydney RTP stipend) in a
configured database, run `.venv/bin/python -m app.manage publish-catalogue` from
`backend`. RMIT remains held. See [deployment and
monitoring instructions](docs/DEPLOYMENT.md).

### Frontend (port 5173)

```bash
cd frontend
npm install
npm run dev
```

The dev server proxies `/api` to `http://127.0.0.1:8000`. Screens load the
published catalogue by default. Set `VITE_PREVIEW_DATA=true` only for explicitly
marked development previews. Production builds never use those fixtures.

Environment variables (never committed): `APP_ENV`, `CORS_ALLOWED_ORIGINS`,
`DATABASE_URL` for the backend.

## Checks

```bash
cd backend  && .venv/bin/python -m pytest
cd frontend && npm run test && npm run lint && npm run typecheck && npm run build
```

Retaining an official source page (checks `robots.txt` first, then keeps the
readable text and its provenance in the private evidence directory, which is not committed):

```bash
cd backend && PYTHONPATH=. .venv/bin/python -m app.collect.snapshot --out ../var/evidence/retained 'https://www.rmit.edu.au/scholarships/research/research-stipend'
```

Finding awards to consider: list the official pages that Scholar Fahad links to
(leads only, written to `var/discovery/scholarfahad.json`; nothing is registered):

```bash
cd backend && .venv/bin/python -m app.discover.scholarfahad
```

PostgreSQL integration tests require a disposable database:
`SCHOLARCHECK_TEST_DATABASE_URL=postgresql://localhost/scholarcheck_test`.
They create and remove isolated schemas and skip when this variable is absent.

`npm run typecheck` runs `tsc -b` because the project uses TypeScript project
references (a bare `tsc --noEmit` would check no files).

## Current status

The validation pipeline, stricter publication gate, published-only catalogue
and detail APIs, connected website, protected problem reports and one-record
monitor are implemented. CGRS D has a retained proposal, separate evidence
adjudications and a passing report; real PostgreSQL tests cover publication,
unsupported-claim rejection and changed-source monitoring. RMIT remains held.
The public contract excludes evidence passages, snapshot IDs, policy and revision
metadata. Source-check dates and official links are public.

The production frontend build and local HTTP smoke test pass. A real hosting
origin, contact address and deployed smoke test remain outstanding. The built-in
model adapter needs runtime API credentials and explicit model IDs; its live
provider call has not been executed, and no credential exists in this workspace.
The documented command adapters, the publish/hold decision and the refusal guards
have been exercised without one (B04 rehearsal, recorded in the
[checkpoint](docs/BUILD-CHECKPOINT.md)). See
[release instructions](docs/DEPLOYMENT.md) and the
[evidence ledger](docs/slices/S01/EVIDENCE.md).

Re-verified on 16 November 2026 (B01, commit `1188df8`, no code changes):
backend **239 passed with 18 database-gated skips**, and **257 passed with no
skips** against a disposable PostgreSQL 18.6 database created for the run and
dropped afterwards; frontend **76 passed**, with lint, typecheck and the
production build all passing. The only warning was FastAPI's httpx test-client
deprecation. No failing check was found, so no release-critical code defect is
open from this baseline; the remaining blockers are the external ones above.


### Launch preparation — 23 December 2026

Branch `launch-prep` made the test suite independent of today's date and added:
per-page titles, page metadata, a favicon and `robots.txt`; finder search, filters
and sort, plus the active detail tab, kept in the link; keyboard-accessible tabs;
an error boundary; security and cache headers; and the self-hosted fonts the
stylesheet already referenced. Frontend **84 passed**; backend **270 passed** against a
disposable PostgreSQL database; the production rehearsal smoke test passed. The
remaining launch steps need owner inputs (host, domain, contact address). See
[the launch checklist](docs/LAUNCH-CHECKLIST.md).

### Local environment and occupied ports

The backend reads process environment variables; to load the private root `.env`
when starting Uvicorn, run from `backend`:

```bash
.venv/bin/python -m uvicorn app.main:app --env-file ../.env --host 127.0.0.1 --port 8017
```

For an alternate backend port, set `VITE_API_PROXY_TARGET=http://127.0.0.1:8017`
in the private `frontend/.env.local`. Leave `VITE_PREVIEW_DATA=false` to load
published database records. Restart Vite after changing environment files.
Without this override the development proxy continues to use port 8000.
Use `http://localhost:5173` for this project's running Vite server; a separate
application can occupy the IPv4 `127.0.0.1:5173` address independently.

The isolated local PostgreSQL setup created for this workspace stores data under
ignored `var/postgres-local`, listens on loopback port 55432, and uses database
`scholarcheck_local`. If stopped, restart it from the project root:

```bash
pg_ctl -D var/postgres-local -l var/postgres-local.log -o '-h 127.0.0.1 -p 55432 -k /tmp' start
```

This cluster uses trust authentication for local development only; do not expose
it on a public interface or use that configuration for a production database.

## Operations

The candidate queue, monitoring, operator page and measures are described in `docs/OPERATIONS.md`.
