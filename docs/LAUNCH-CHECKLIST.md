# Launch checklist

Audit prepared 23 December 2026 on branch `launch-prep` (from `main` at
`d30ceae`). Baseline at that point: backend tests all pass (database-gated tests
skip without `SCHOLARCHECK_TEST_DATABASE_URL`). Frontend lint, typecheck and build
pass, but 3 of 75 tests failed because their fixture deadlines (December 2026)
had passed on the real clock.

## A. Code work (done on this branch, one commit per item)

- [x] A1. Make deadline tests independent of the real date (pin the test clock)
- [x] A2. Page titles: each scholarship page sets `document.title`; not-found and home pages reset it
- [x] A3. Head metadata: description, Open Graph/Twitter tags, theme colour, SVG favicon, `robots.txt`
- [x] A4. Finder state in the URL: search, level, funding, country and sort survive Back from a detail page and can be shared
- [x] A5. Detail tabs: arrow/Home/End keyboard navigation (WAI-ARIA tabs) and the active tab kept in the URL so it can be linked to
- [x] A6. Error boundary: a rendering crash shows a recoverable message, not a blank page
- [x] A7. Backend production hardening: security headers on every response, long cache for hashed assets, no cache for `index.html`
- [x] A8. Re-run every check and update README status
- [x] Found during A7: the stylesheet loaded `/fonts/*.woff2` but the font files
      were never in the repository, so every visitor got system fonts. The official
      Inter and Source Serif 4 variable WOFF2 files (SIL OFL) are now in
      `frontend/public/fonts` with their licences.

### Verification on this branch (23 December 2026)

| Check | Result |
|---|---|
| Frontend `npm run test` | **84 passed** (was 72 passed, 3 failed) |
| Frontend lint, typecheck, production build | all pass |
| Backend `pytest` without a database | **252 passed, 18 skipped** |
| Backend `pytest` with a disposable PostgreSQL (`SCHOLARCHECK_TEST_DATABASE_URL`) | **270 passed, 0 skipped**; database dropped afterwards |
| Production rehearsal: `app.manage init` + `publish-launch` on a disposable database, Uvicorn with `APP_ENV=production`, `FRONTEND_DIST`, `--no-proxy-headers` | `scripts/smoke.py --report --require-contact` **passed** (placeholder contact used for the rehearsal only) |
| Served files | `/`, `/favicon.svg`, `/robots.txt`, `/fonts/Inter-Variable.woff2` all 200 with correct types; CSP, HSTS, `no-cache` on `/` and `immutable` on hashed assets present |

Not checked: a visual pass in a real browser with the new content security
policy applied. The built page has no inline scripts and no `eval`, so nothing
it uses should be blocked. Still, open the deployed site once and check the
browser console before announcing.

## B. Owner inputs (cannot be done from the repository)

- [ ] B1. Hosting target (a VM with Docker Compose, or a native Python + PostgreSQL host)
- [ ] B2. Domain and HTTPS → set `PUBLIC_ORIGIN` and `CORS_ALLOWED_ORIGINS`
- [ ] B3. Real contact address → set `CONTACT_EMAIL` (the footer link stays hidden until it is set)
- [ ] B4. `POSTGRES_PASSWORD` and a fresh `REPORT_HASH_KEY` for production (do not reuse the local one)
- [ ] B5. Deploy, run `python -m app.manage init` and `publish-catalogue`, then
      `scripts/smoke.py https://<origin> --report --require-contact`
- [ ] B6. Backups: schedule a `pg_dump` and test restoring it once

## Launch-day runbook (native host; Compose equivalents are in DEPLOYMENT.md)

1. Merge `launch-prep` into `main` (or deploy the branch directly).
2. On the host, set environment variables outside the repository: `APP_ENV=production`,
   `DATABASE_URL`, `FRONTEND_DIST`, `CORS_ALLOWED_ORIGINS=https://<origin>`,
   `CONTACT_EMAIL`, a new random `REPORT_HASH_KEY` (`python -c "import secrets; print(secrets.token_hex(32))"`).
3. `cd frontend && npm ci && npm run build`
4. `cd backend && pip install -e . && python -m app.manage init && python -m app.manage publish-catalogue`
5. Start `uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers` behind a
   TLS proxy (Caddy or nginx) for the origin.
6. `python scripts/smoke.py https://<origin> --report --require-contact`
7. Open the site on a phone and a desktop; check the browser console is clean.

## C. Content risk (decide before announcing)

- Only `cgsd-doctoral` has a published revision. RMIT is held. A fresh live
  re-check of CGRS D on 19 November returned **hold** (22 reasons; see
  `BUILD-CHECKPOINT.md`). Revision 1 stays public because the page text has not
  changed, but launch publicity must not imply broad country or degree coverage.
- Growing the catalogue (B05) means getting more candidates through the evidence
  gate. The gates must not be relaxed to do it.
