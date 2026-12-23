# Extraction benchmark

Goal: raise the share of new records that reach the right gate decision with no
human edits, without relaxing any gate.

## Planned comparison of model setups (not run)

Fixing causes one by one has not raised accuracy on unseen pages, so the next question is whether the model is the limit.
`content/benchmark/compare-models-1.json` holds 24 pages of the three finished tests, chosen at random (seed 1): 20 awards and
4 unsuitable pages. They were seen before, so `score` refuses them and the comparison can never open the release.

| Setup | Extraction | Checking and blind reading | Estimated cost |
|---|---|---|---|
| A | `deepseek-flash` | `deepseek-flash` | about $0.45 |
| B | `deepseek-v4-pro` | `deepseek-flash` | about $1.05 |

The estimate uses the average tokens of the 91 test pages (per page: extraction 10,100 in and 14,500 out, the rest 11,400 in and
11,400 out) and DeepSeek's off-peak prices of 24 December 2026. Peak hours cost twice as much. Setup B may use more
or fewer tokens. Records are to be graded in mixed order without knowing the setup.

## Third release evaluation: failed, 24 December 2026

24 unseen pages from Auckland, Edinburgh, Toronto and UBC, code frozen at `cd86c06` (`assurance.3`), one run each.

| Measure | Result |
|---|---|
| Pages of a documented degree award | 20 |
| Accurate, after automatic correction | 3 (15%; 95% interval about 5% to 36%) |
| Accurate on the first attempt | 1 |
| Ready with a minor error | 9 |
| Critical | 2: Rhodes shown as study in Canada, not Oxford; a UBC budget divided by faculties accepted as an award |
| Held although publishable | 7 |
| Unsuitable pages refused | 3 of 4 |
| Cost | $0.44, 103 model calls, 1.22 million tokens |

This is worse than the second test (15 of 29). Three of the nine minor errors came from the previous fix: it showed donors as
the provider of Auckland awards, and it had only been checked by replays, which held no answers to the new question. The other
causes were mostly new. Fixing each cause after a test has therefore **not** been shown to raise accuracy on unseen pages.

The causes are fixed with cases in `backend/tests/test_release_failures_3.py` (`assurance.4`); their effect on unseen pages
is unmeasured. Grades: `content/benchmark/release-20261225-grades.json`.

## Second release evaluation: failed, 24 December 2026

34 new unseen pages, code frozen at `7779341` (rules `s01.publication.12+assurance.2`), one run each. The targets were
24 of 29 accurate, no serious error, and all five unsuitable pages refused. Graded by hand by one grader.

| Measure | Result | Target |
|---|---|---|
| Pages of a documented degree award | 29 | |
| Accurate, after automatic correction | 15 (52%; 95% interval about 34% to 69%) | 24 |
| Accurate on the first attempt | 10 (34%) | |
| Ready with a minor error | 7 | |
| Held although publishable | 7 | |
| Unsuitable pages refused | 3 of 5 | 5 of 5 |
| Unsuitable pages accepted (critical by rule) | 2 | 0 |
| Cost | $0.52, 133 model calls, 1.41 million tokens | $1.00 |

No ready record of a real award had a wrong date, amount, currency or nationality rule. The two critical errors are a page
about a group of awards (Toronto need-based awards) and a prize for people who have finished the degree (Auckland, Judge
Karina Williams). The seven minor errors: the listing university shown as the provider of another body's award (3), money
without a stated purpose shown as living support (2), tuition-free study shown as partly covered (1), a level guessed from
"postgraduate" (1). Grades and notes: `content/benchmark/release-20261224-grades.json`.

Each cause that code can settle has a rule and a case in `backend/tests/test_release_failures_2.py` (`assurance.3`). In a free
replay of the saved answers both critical errors are stopped. **The replay is development evidence only.** The new questions
to the blind reader (is this one award, who gives it) have not been put to a model yet, so their effect is unmeasured.
Still held on purpose: awards that can be used in any country, and pages that say only "postgraduate" when their rules do too.

## First release evaluation: failed, 24 December 2026

33 official pages that no model had read, chosen at random from university and government listings, one run each
(`deepseek-flash`, rules `s01.publication.12+assurance.1`, commit `e7930a5`). Every ready record was graded by hand by
one grader against its page. The "accurate" share needed is 80%.

| Measure | Result |
|---|---|
| Pages of a documented degree award | 26 |
| Accurate | 10 (38%; 95% interval about 22% to 57%) |
| Usable, with a minor error | 3 |
| Critical error | 1: UBC prints "Discontinued"; the record said closed, ask about the next round |
| Held although publishable | 12 |
| Out-of-scope or empty pages refused | 7 of 7 |
| Cost | $0.55, 1.65 million tokens, about $0.017 a page |

Grades: `content/benchmark/release-20261223-grades.json`. The result in `content/publication/reliability.json` keeps the
release closed. Most of the 12 were held for one disputed field after the repairs. Each cause is now a rule with a case in
`backend/tests/test_release_failures.py` (`assurance.2`). In a free replay of the saved answers, five of the 12 pass
the code checks and the critical error is stopped. The blind reader is not part of that replay: its answers were not saved in
that run (they are now), so the replay does not show the final result. **These pages are now development evidence: only a new set of unseen pages can show whether the
system is reliable.**

## Phase 2 results — 23 December 2026

DeepSeek Flash (`deepseek-flash`). Every published record was read by hand against the saved
official page; the checker's verdict was not used as proof. One grader, one run per held-out page.

| Measure | Held-out, 24 pages | Benchmark, 4 cases x 3 | Rerun of the 24 after fixes | Target |
|---|---|---|---|---|
| Policy | `.8` | `.8` | `.9` | |
| Should publish | 23 | 9 | 20 | |
| Accurate, first extraction | 6 (26%) | 5 (56%) | 11 (55%) | 70% |
| Accurate, at most one extra extraction | 12 (52%) | 8 (89%) | 14 (70%) | 80% |
| Published | 17 | 9 | 16 | |
| Published but wrong | 2 | 1 | 1 | 0 |
| Accurate among published | 15 of 17 (88%) | 8 of 9 (89%) | 15 of 16 (94%) | |
| Held although publishable | 6 | 0 | 4 | |
| Rightly held | 1 | 3 of 3 (RMIT) | 1 | |

**The release targets are not met.** Only the first column is independent evidence. The fixes were
written after reading its failures, so the rerun shows that they work on these pages, not on new ones.

- Held-out grades and reasons: `content/benchmark/unseen-20261223-grades.json`. Five more pages were
  chosen and could not be read (three refused by robots rules, one missing, one unreachable).
- Eight held-out pages are on providers the catalogue does not approve. They were first refused for that
  reason, then run again with the providers approved for that run only; the second run is counted.
- The held-out page counted as rightly held is a cyberattack notice. A seventh hold (China Scholarship Council at
  Toronto) was right for that draft, but the page itself could be published, so it counts as publishable.
- Wrong, held-out: Mackenzie King ("awarded annually" shown as a yearly payment), Naylor (professional
  master's left out). Wrong, benchmark: CGRS D run 2 leaves out the $5,000 Indigenous supplement. Wrong,
  rerun: Iranian Memorial had a second, blank benefit; policy `.10` refuses that.
- The rerun lost three pages to a network failure; they are left out of its column. Its UQ
  record also gives the application month as the intake, a field no page shows.
- Cost: 88 model calls for 15 accurate held-out records, about 6 each. The account fell by $1.47 over
  about 70 runs, roughly $0.02 a run or $0.03 to $0.04 per accurate record.

### Rerun after the coverage fix (policy `.11`, same 24 pages, development evidence only)

| Measure | Result | Target |
|---|---|---|
| Accurate, first extraction | 11 of 23 (48%) | 70% |
| Accurate, at most one extra extraction | 19 of 23 (83%) | 80% |
| Published | 20, all 20 accurate | 0 wrong |
| Held although publishable | 3 (one of those drafts was wrong and rightly held) | |
| Rightly refused | 1 (DAAD notice) | |

No run was lost this time; the policy `.9` rerun lost three, so the two columns do not cover the same pages.
Grades: `content/benchmark/unseen-20261223-rerun-policy11-grades.json`. Naylor was accurate only after
two extra extractions. Cost: $0.36. The pages have now shaped two rounds of fixes, so 83% and zero wrong
do not show that the release targets are met; that needs pages nobody has worked on.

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

## Historical data — rescored 23 December 2026 (free, from saved outputs)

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

## Live baseline — 23 December 2026

GPT-4.1 for both passes, `html-text/1`, the original prompt, no retry; 4 cases,
3 runs each, 298,860 tokens. Outputs are in the ignored `var/eval/baseline-20261223/`.

| Measure | Value |
|---|---|
| Unassisted publish rate | 0 of 9 |
| Mechanical pass rate (publish cases) | 0 of 9 |
| Correct hold rate (RMIT) | 1 of 3; the other two failed before a decision |
| Mean value recall | 0.474 |
| Stage reached, all 12 | decided 6, candidate 4, proposal schema 2 |

UdeM's page describes several awards by study level. Runs extracted the
bachelor tiers while the reference is the doctoral award, so its recall partly
measures scope choice. The pipeline does not tell the extractor which award is
wanted; that needs deciding before UdeM's score is read as extraction quality.

## Changes made since, not yet measured live

- Parser `html-text/2`: table rows on one line, template residue removed.
- Prompt: states the gate rules the runs above broke.
- One automatic retry listing every mechanical problem. `first try publish
  rate` counts only runs that needed no retry. The monitor does not use it yet.

The next live run (`run --repeats 3`) uses all three. `--parser html-text/1
--retries 0` isolates the prompt change.

## Targeted benchmark — 23 December 2026

A new benchmark, not a rerun of the baseline: the extractor is told which one
award to extract. GPT-4.1 for both passes, commit `51ffeab`, 4 cases, 3 runs
each, 482,431 tokens. The target, `html-text/2`, the prompt rules and the retry
changed together, so this shows what the new setup does, **not which change
caused it**. Outputs are in the ignored `var/eval/targeted-20261223/`.

| Measure | Baseline | Targeted |
|---|---|---|
| Publish decision, first try | 0 of 9 | 0 of 9 |
| Publish decision, after one automatic retry | not available | 2 of 9 (both Sydney) |
| **Published records that are also accurate (read against the source)** | 0 of 9 | **0 of 9** |
| On the target award | not targeted | 9 of 9 |
| Correct hold (RMIT) | 1 of 3 | 1 of 3 |
| Mean value recall | 0.474 | 0.528 |
| Mean tokens per run | 24,905 | 40,203 |

All 12 runs needed the retry. The harness never writes to a database, so
neither record was published to the catalogue.

### Both publish decisions were wrong

- **Sydney run 2** marks all four deadlines "not stated" while quoting the
  table rows that contain them. The gate and the checker only examine stated
  facts, so a false "unspecified" passes. It did so on both attempts; the new
  prompt line tying a deadline to a stated stage may have encouraged it.
- **Sydney run 3** says applicants "must not have previously received" a
  scholarship or completed a course at that level. The page says *preference
  may be given* to such applicants. The checker marked both claims supported.

The checker returned 116 verdicts in this run and rejected none, as in the
baseline. Its approvals are therefore not yet evidence of accuracy, and the
publish rate alone must not be read as a quality measure.

### Why the other seven publish-case runs failed (final attempt)

| Run | Code-check failure |
|---|---|
| CGRS D 1, 2 | facts name `rule:36months` where the record's rule is `rule-36months` |
| CGRS D 3 | `grant` not in its quote; programme fact differs; deadline without stage; unused evidence |
| UdeM 1, 2 | only unused evidence entries |
| UdeM 3 | reworded period; unused evidence |
| Sydney 1 | fact about a rule missing from the record |

The dropped-prefix slip accounts for 4 of the 5 runs that stopped at the
candidate stage (CGRS D 1 and 2, RMIT 1 and 3). Full reasons for each attempt
are in `results.jsonl` and `summary.md` of the run.

### Next

1. Catch false omissions: refuse "unspecified" when the quoted row or cited
   page visibly holds a date, amount or year for that field.
2. Test the checker on known-wrong claims (preference stated as requirement,
   wrong year, wrong award) and measure how many it rejects.
3. Then remove the id slip and unused-evidence failures in code. Doing this
   first would raise the publish rate without making records more accurate.

## Checker test on known mistakes (23 December 2026)

A checker that approves everything looks perfect on correct records, so `checker_probe` damages the
three verified references one way at a time (wrong stage, invented restriction, a stated deadline
called "not stated", and so on) and counts how many the checker refuses.

| Checker | First instructions (18 damaged) | Revised instructions (17 damaged) |
|---|---|---|
| gpt-4.1-2025-04-14 | 11 | not run |
| gpt-5.4-mini-2026-03-17 | 17 | 17 |
| gpt-5.4-2026-03-05 | 16 | 17 |

Two damaged cases were invalid in the first round, because the altered claim was still true: one was
removed and one corrected. The instructions were revised on these same records, so 17 of 17 is not an
unseen result. gpt-5.4-mini also objected to 13 fields of the undamaged CGRS D record and gpt-5.4 to
3, mostly correctly, so gpt-5.4 is the recommended checker. It showed that the first three
published records have faults: UdeM's page states Canadian dollars, and the UdeM and Sydney awards are
not limited to the doctoral study recorded.

## New protocol with DeepSeek Flash (23 December 2026)

The model writes each value once, code compiles the proposal, and a separate check must support every
field. `deepseek-flash` does both passes at high effort. The model, the protocol and the rules all
changed together, so no single change can be credited with the difference.

**Checker test:** 17 of 17 damaged records caught, 2 objections to the undamaged ones. It is weaker
than gpt-5.4 at noticing that a record is incomplete.

### Unseen candidates: the fair test

29 candidates never used during development, with the code frozen at `7c44d6b`. "Accurate" means a
person or assistant read the whole record against its page, not that the gate passed it.

| Result | Count |
|---|---|
| Site refused automated visits | 3 of 29 |
| Published | 16 of 26 fetched |
| Published and accurate | 13 of 26 |
| **Published but wrong** | **3 of 26** (all KAAD) |
| Published on the first try | 4 of 26 (3 accurate) |
| Held | 10 of 26 |

The three errors: two conditional loans recorded as plain loans, and second-stage deadlines shown as
application deadlines. The checker had approved all three, so its approval is not proof of accuracy.

After fixing the causes, nine of the ten holds published; the tenth site began refusing visits. One of
the nine was wrong at first (money paid to a department shown as a student benefit) and was corrected.
These results came **after** the fixes and are not unseen results.

### Original benchmark, rerun

Same 4 cases, 3 runs each, code `58b3310`. These pages were used during
development. The harness does not use the checker's objections to repair a record; the queue does.

| Measure | GPT-4.1, baseline | GPT-4.1, targeted | DeepSeek Flash, new protocol |
|---|---|---|---|
| Publish decision, first try | 0 of 9 | 0 of 9 | 3 of 9 |
| Publish decision, after one retry | not available | 2 of 9 | 6 of 9 |
| Published and accurate | 0 of 9 | 0 of 9 | 6 of 9 (corrected, see below) |
| Correct hold (RMIT) | 1 of 3 | 1 of 3 | 3 of 3 |

Correction, 23 December 2026: this table first said 4 of 9, because Sydney runs 2 and 3 were thought to
omit that one 2028 deadline is an estimate. The saved records show both did label it. Run 1 did not, and
it was held. The three holds:
Sydney 1 (the same estimate), Montréal 2 (a stage called "not stated"), CGRS D 3 (a condition dropped
from a supplement).

### Why the original nine failed

Mostly bookkeeping: mismatched ids, unused evidence entries, reworded periods. Code now does that
work. The rest were wrong claims the old checker approved, such as a preference stated as a
requirement and stated deadlines called "not stated"; the new checker must compare each claim and
answer every "not stated".
