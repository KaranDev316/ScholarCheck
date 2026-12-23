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
| **Run everything, without a person** | `python -m app.autopilot` (`--once` for one round) |
| Read the listing pages that are due / the sources that failed; no model | `python -m app.ingest discover` / `recover` |
| Stop / restart publication in an incident | `python -m app.operations pause` / `resume` |
| Release evaluation (`run` uses the model) | `python -m app.evaluation.release_check select\|run\|score NAME` |
| Recheck records that are due / all now | `python -m app.monitoring.worker` / `--force` |
| Keep monitoring running | `python -m app.monitoring.worker --loop` |
| Print stored measures | `python -m app.operations [--cohort unseen]` |
| Save / load checked records as files | `python -m app.manage export-catalogue` / `publish-catalogue` |
| Test the checker on known mistakes | `python -m app.evaluation.checker_probe --out DIR` |

## Candidate states

`queued → fetched → validating → extracted`, then `published`, `on_hold` (the page was read, the
evidence does not support a record) or `failed` (the page or the model could not be reached).
Nothing waits for a person:

| What happened | Next attempt |
|---|---|
| Site or model unreachable | 1, 2, 4, 8 hours, then 7, 30 and 90 days |
| No model credit or key | 6 hours; not counted as an attempt |
| The page does not support the record | 7, 30, 90 days. Same page and same rules: no model call |
| Not a degree award | never |

`content/backlog.json` holds awards whose page could not be used, `content/discovery.json` the listing pages. Both are
visited without a model. Public bodies' reserved domains (`gov.uk`, `gob.mx`, `ac.jp`, ...) are official by rule. Another
provider site must be listed in `app/publication/policy.py`.

## The autopilot

One round every 15 minutes: read listings, revisit failed sources, process the queue, recheck what is due, publish what is
verified. A fault in one step or record does not stop the rest. `DAILY_TOKEN_LIMIT` (3,000,000) bounds model use; at the
limit pages are still fetched and changes saved. It must run on a server: on a laptop it stops when the laptop sleeps.
Late rounds lose no change, because each recheck compares the page with the published version.

## Monitoring

A record joins the schedule in the same transaction that publishes it. Each is rechecked every 24
hours; failures back off from 2 to 24 hours. A page change is ignored only when every quoted passage
is still there and no changed line mentions a date, figure, eligibility or availability term.
Everything else is extracted, checked and gated again. An unchanged page uses no model, unless newer rules find a mistake
in the published record. A failure or hold never alters the published
version. A record is stale after 72 hours without a successful recheck.

## Operations page

Set `OPERATOR_TOKEN` (24+ random characters) and open `/#operations`. Without it the API is closed.
The page is optional. It shows health, the release state, failures with reasons, proposals, history and measures. An
operator can ask for a retry or recheck, and publish or reject a verified proposal early. Serve it over HTTPS only.

## Measures

Extraction rates use each candidate's first *completed* attempt, so a source or model outage counts
as an outage, not as a failed extraction. Each rate is shown with its count and total.
