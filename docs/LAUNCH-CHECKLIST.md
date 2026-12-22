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
- [ ] A8. Re-run every check and update README status

## B. Owner inputs (cannot be done from the repository)

- [ ] B1. Hosting target (a VM with Docker Compose, or a native Python + PostgreSQL host)
- [ ] B2. Domain and HTTPS → set `PUBLIC_ORIGIN` and `CORS_ALLOWED_ORIGINS`
- [ ] B3. Real contact address → set `CONTACT_EMAIL` (the footer link stays hidden until it is set)
- [ ] B4. `POSTGRES_PASSWORD` and a fresh `REPORT_HASH_KEY` for production (do not reuse the local one)
- [ ] B5. Deploy, run `python -m app.manage init` and `publish-launch`, then
      `scripts/smoke.py https://<origin> --report --require-contact`
- [ ] B6. Backups: schedule a `pg_dump` and test restoring it once

## C. Content risk (decide before announcing)

- Only `cgsd-doctoral` has a published revision. RMIT is held. A fresh live
  re-check of CGRS D on 19 November returned **hold** (22 reasons; see
  `BUILD-CHECKPOINT.md`). Revision 1 stays public because the page text has not
  changed, but launch publicity must not imply broad country or degree coverage.
- Growing the catalogue (B05) means getting more candidates through the evidence
  gate. The gates must not be relaxed to do it.
