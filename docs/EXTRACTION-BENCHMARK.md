# Extraction benchmark

Goal: raise the share of new records that reach the right gate decision with no
human edits, without relaxing any gate.

## Harness

`backend/app/evaluation/harness.py`, cases in `content/benchmark/cases.json`.

```bash
cd backend
.venv/bin/python -m app.evaluation.harness offline              # free: references pass, self-score 1.0
.venv/bin/python -m app.evaluation.harness run --repeats 3      # live model calls (~30k tokens per run)
.venv/bin/python -m app.evaluation.harness rescore ../var/eval/<run>   # free: recompute from saved outputs
```

Each run goes through the real `pipeline.validate` and is classified by the
furthest stage reached: `extraction_call`, `proposal_schema`, `candidate`,
`checker_call`, `checker_schema`, `evidence_check`, `decided`.

| Measure | Meaning |
|---|---|
| unassisted publish rate | Publish-expected runs that reached `publish`. The headline number. |
| correct hold rate | Hold-expected runs (RMIT) that held. Reported apart: holding is easy. |
| mechanical pass rate | The extraction passes the code gate if every claim were supported. Free; isolates extraction/parsing defects the checker can never fix. |
| value recall / precision | Id-agnostic agreement with the reference proposal on amounts, currencies, rate years, deadlines, intakes, periods, coverage, relationships and stages. |

Cases: CGRS D, UdeM and Sydney (expected publish, with the hand-written B05
references) and RMIT (expected hold). Four cases is too few for a stable rate;
add retained pages as they are collected.

## Baseline — 23 December 2026 (free, from saved outputs)

Seven saved live GPT-4.1 extractions of CGRS D (19 November 2026) were rescored
against the snapshots each run used, and the two B05 live attempts (UdeM,
Sydney) are recorded from their refusals.

**Mechanical pass: 0 of 9. Unassisted publish: 0 of 9.** Value recall against
the CGRS D reference: 0.33–0.67.

| Failure | Runs | Example |
|---|---|---|
| Value paraphrased instead of quoted | 3 | route `institutional submission` where the page says "Through a Canadian institution"; `grant` cited to a line without "scholarship"/"award" |
| Required facts missing | 2 | component without `coverage`, `currency`, `rate_year` facts |
| Schema violation | 2 | empty `institution`; extra `deadline` field on a round; invented fact kind |
| Quote not in snapshot / not stating its value | 2 | `fc-indigenous-supplement` description; UdeM `6879.6` |
| Repeated fact key | 1 | two `rule:rule-hdr` restrictions (Sydney) |
| Evidence entry no fact uses | 1 | `ev-funding-duration` |
| Deadline stage never stated | 7 of 7 CGRS D | `stage=scholarship` missing in every saved run |

## What the failures point to

1. **Single-line quotes.** `model_pass._quote_protocol` splits each page on
   newlines and makes the model pick one block per excerpt. It cannot quote a
   label together with its value, so relationship, coverage and route facts get
   cited to lines that lack the words the gate looks for.
2. **Flattened tables.** Parser `html-text/1` writes one table cell per line, so
   amount, currency, period and year never share a row (the UdeM amount).
   Page noise (image paths, `ispopup`, icon paths) also enters snapshots.
3. **Free-form facts.** The model writes fact keys and values freely. A
   skeleton of required facts per subject, and values constrained to the quoted
   text for route/intake/deadline, would remove the missing, repeated and
   paraphrased cases.
4. **No local feedback.** `extract_candidate` errors are deterministic and
   cheap. Returning them to the extractor once before the checker runs should
   be measured as a separate "passed after one automatic retry" rate.

Next: a live baseline (`run --repeats 3`, about 360k tokens) to replace the
historical data, then parser `html-text/2` and the extraction changes above,
each measured against it.
