# Status and verification log

## Implementation status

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
[checkpoint](BUILD-CHECKPOINT.md)). See
[release instructions](DEPLOYMENT.md) and the
[evidence ledger](slices/S01/EVIDENCE.md).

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
[the launch checklist](LAUNCH-CHECKLIST.md).

## Local environment and occupied ports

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
