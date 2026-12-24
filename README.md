# ScholarCheck

A scholarship finder that publishes only what it can trace to an official source.

Scholarship sites often repeat outdated deadlines and eligibility rules. ScholarCheck keeps a copy of the official page, checks each claim against that text, and shows visitors when the source was last checked. Anything unclear or contradictory is held back with a reason.

**Status:** working locally and preparing for launch, with one scholarship cleared for publication. It is not publicly hosted yet. Details are in the [status log](docs/STATUS.md).

## How a listing gets published

```mermaid
flowchart LR
    A[Official page] --> B[Saved snapshot]
    B --> C[AI proposes facts]
    B --> D[Separate AI evidence check]
    C --> D
    D --> E{Publication rules in code}
    E -->|pass| F[(Published revision)]
    E -->|unclear| G[Held with reasons]
    F --> H[Public API and website]
```

- **AI proposes, code decides.** Model output is never published directly. Fixed rules check sources, exact excerpts, dates, conflicts and duplicates.
- **Published revisions are immutable.** The public API reads only those revisions and never exposes drafts or internal evidence.
- **Collection is polite.** The collector checks `robots.txt` before saving a page.
- **Changes are monitored.** A worker rechecks a published scholarship and keeps the last good version if the source fails.

The live AI provider call has not been run yet; the pipeline has been tested through its command adapters. See the [architecture](docs/ARCHITECTURE.md), [publication policy](docs/PUBLICATION-POLICY.md) and [roadmap](docs/ROADMAP.md).

## Stack

| Layer | Choice |
|---|---|
| Frontend | React 19 + TypeScript (strict), Vite 8, Vitest + Testing Library |
| Backend | FastAPI, Python 3.12+ |
| Data | PostgreSQL |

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

Alternate ports and the local database setup are covered in the [status log](docs/STATUS.md#local-environment-and-occupied-ports).

## Operations

The candidate queue, monitoring, operator page and measures are described in `docs/OPERATIONS.md`.
