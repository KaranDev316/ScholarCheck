# Running the pipeline

All commands run from `backend` with `DATABASE_URL` set. Extraction and checking also need
`EXTRACT_MODEL`, `CHECK_MODEL` and an API key (optionally `EXTRACT_EFFORT`, `CHECK_EFFORT`).
The model name picks the service: `deepseek-*` uses `DEEPSEEK_API_KEY`, anything else `OPENAI_API_KEY`.
To load them from `.env`: `set -a; source ../.env; set +a`.

| Task | Command |
|---|---|
| Create or update the database (safe to repeat) | `python -m app.manage init` |
| Add candidates from `content/candidates.json` | `python -m app.ingest register` |
| Check candidate sources without a model | `python -m app.ingest check-sources` |
| Test the model keys (one tiny request each) | `python -m app.ingest check-models` |
| Process the queue | `python -m app.ingest run --workers 3` |
| Retry a held or failed candidate | `python -m app.ingest retry ID` |
| Recheck records that are due / all now | `python -m app.monitoring.worker` / `--force` |
| Keep monitoring running | `python -m app.monitoring.worker --loop` |
| Print stored measures | `python -m app.operations [--cohort unseen]` |
| Save / load checked records as files | `python -m app.manage export-catalogue` / `publish-catalogue` |
| Test the checker on known mistakes | `python -m app.evaluation.checker_probe --out DIR` |

## Candidate states

`queued → fetched → validating → extracted`, then `published`, `on_hold` (the page was read, the
evidence does not support a record) or `failed` (the page or the model could not be reached).
Only passing faults are retried automatically: after 1, 2, 4 and 8 hours, then an operator decides.
A hold is never retried automatically. New sources need their host in
`APPROVED_SOURCE_HOSTS` (`app/publication/policy.py`).

## Monitoring

A record joins the schedule in the same transaction that publishes it. Each is rechecked every 24
hours; failures back off from 2 to 24 hours. A page change is ignored only when every quoted passage
is still there and no changed line mentions a date, figure, eligibility or availability term.
Everything else is extracted, checked and gated again. A failure or hold never alters the published
version. A record is stale after 72 hours without a successful recheck.

## Operations page

Set `OPERATOR_TOKEN` (24+ random characters) and open `/#operations`. Without it the API is closed.
It shows failures with reasons, held proposals, history and measures. An operator can ask for a retry
or a recheck; nothing there can publish. Serve it over HTTPS only.

## Measures

Extraction rates use each candidate's first *completed* attempt, so a source or model outage counts
as an outage, not as a failed extraction. Each rate is shown with its count and total.
