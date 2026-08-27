# Synthetic demo datasets (BUILD 1)

## What Northstar Cloud is

"Northstar Cloud" is a fictional B2B SaaS company invented for this
project. It sells to businesses in Brazil, prices deals in BRL, runs a
consultative B2B sales motion, and has a typical deal size around
BRL 80,000 with a normal sales cycle of roughly 45-75 days.

**Nothing about Northstar Cloud is real.** The company name, account
names, deal names, owners, and every data point in these datasets are
synthetic and were invented for this project. No real company, customer,
contact, CRM export, or personal data was used to produce them.

## Why these datasets exist

RevOps AI OS needs a controlled, reproducible benchmark to develop and
test future stages of the pipeline (metrics, scoring, detection, and
eventually the Pipeline Doctor agent) against data with **known**
properties, before those stages ever touch real customer data. Real CRM
exports can't serve that purpose: you don't know in advance what's wrong
with them, so you can't verify that a detector correctly found (or
correctly didn't find) a given problem.

These datasets exist to close that gap:

- **`demo-b2b-problematic.csv`** deliberately contains 12 specific,
  documented anomalies, so a future detector's output can be checked
  against a known answer key.
- **`demo-b2b-healthy.csv`** deliberately contains none of those
  anomalies, so a future detector can be checked for false positives --
  it should not invent critical problems where none exist.
- **`demo-b2b-poor-data.csv`** is deliberately incomplete and shallow, so
  a future detector can be checked for honesty: it should report
  `INSUFFICIENT_DATA` rather than drawing conclusions the data can't
  support.

## How to regenerate them

From the repository root, with the project's virtual environment active:

```
python -m scripts.generate_demo_data --seed 42
```

This writes all three CSVs to `examples/datasets/` and all three golden
truth files to `examples/golden_truth/`, overwriting whatever is there.
Running it again with the same seed reproduces byte-identical output --
see [Reproducibility](#reproducibility) below. See
`scripts/generate_demo_data/README.md` for the full CLI reference.

## What each dataset represents

All three share one company (Northstar Cloud), one pipeline (Qualification
-> Discovery -> Demo -> Proposal -> Negotiation -> Closed Won / Closed
Lost), the same 5 synthetic owners (Ana, Bruno, Carla, Diego, Eduardo),
the same 7 sources, and the same 3 segments (SMB, Mid-Market, Enterprise).
They are generated as of a fixed, synthetic reference date,
**2026-06-30** (`config.ANALYSIS_DATE`) -- not the real "today" -- so that
"recent vs. historical" comparisons stay reproducible forever, no matter
when the generator is actually run.

### `demo-b2b-problematic.csv`

~300 deals (303 rows, including 3 intentional duplicate rows) over the
prior 12 months, with 12 anomalies planted on purpose:

| # | Anomaly | What was planted |
|---|---|---|
| 1 | Proposal Bottleneck | Deals created in the last ~120 days that reached Proposal are dwelling there ~3x longer than an older cohort of Proposal deals. |
| 2 | Outbound Conversion Deterioration | Outbound win rate drops from 35% (historical) to <7% (last 90 days). |
| 3 | Pipeline Concentration | The 5 largest OPEN deals hold ~35-45% of total open pipeline value. |
| 4 | Stale Deals | 20 OPEN deals have `last_activity_at` 90-180 days old. |
| 5 | Unrealistic Close Dates | ~10 early-stage (Qualification/Discovery) OPEN deals have `expected_close_date` within 3-14 days of the analysis date. |
| 6 | Sales Cycle Deterioration | Recent WON deals close in ~114 days on average, vs. ~53 days historically. |
| 7 | Owner Bottleneck | Owner "Diego" has the lowest win rate (materially below every other owner) and the largest share of stale deals, by construction. |
| 8 | Missing Source Data | ~18% of deals created in the last 90 days have a blank `source`. |
| 9 | Duplicate Records | 3 `deal_id`s each appear twice. |
| 10 | Invalid Dates | 4 deals have `expected_close_date` before `created_at`. |
| 11 | High-value Outliers | The same 5 concentration deals (BRL 900K-2.5M) sit far above the typical BRL 80K deal size -- above what any naturally-sampled deal can reach (segment amount ranges cap at BRL 450K). |
| 12 | Win Rate Deterioration | Overall closed-deal win rate drops from ~38% (historical) to ~20% (last 90 days). |

See `examples/golden_truth/problematic-truth.json` for the exact,
machine-readable version of this list (thresholds, computed values, and
affected `deal_id`s).

A few of these anomalies deliberately overlap on the same rows (e.g. the
5 concentration/outlier deals are also flagged stale) -- that's
intentional layering, not a mistake: a huge deal that's also gone quiet
is a realistic, and worse, combined signal.

### `demo-b2b-healthy.csv`

~300 deals over the same 12-month window, generated with the same
mechanics but no deliberate anomaly: stable win rate (~35%, both
historically and recently), even Proposal dwell times, no pipeline
concentration, no stale-deal cluster, no owner or source outlier, and
complete data on every row. This is BUILD 1's negative control: a future
Pipeline Doctor should not invent a critical finding here. `tests/test_generate_demo_data.py`
asserts this dataset stays safely clear of every threshold the
problematic dataset intentionally crosses.

### `demo-b2b-poor-data.csv`

A smaller (90-deal), shallow (~60 days of history) dataset with
controlled missingness: ~40% missing `source`, ~35% missing
`last_activity_at`, ~30% missing `stage_entered_at`, and a shorter history
window than any trend analysis could responsibly use. This dataset exists
to test that future analysis reports `INSUFFICIENT_DATA` instead of
inventing a conclusion the data can't support.

## Data contract

Every dataset shares one CSV schema (22 columns): `deal_id, deal_name,
account_id, account_name, stage, amount, currency, status, owner,
created_at, stage_entered_at, expected_close_date, closed_at,
last_activity_at, source, channel, campaign, segment, industry, product,
pipeline, probability, loss_reason, activity_count, region`.

- `status` is one of `OPEN`, `WON`, `LOST`.
- All dates are `YYYY-MM-DD`, or blank if not applicable/missing.
- `amount` is a plain integer in `currency` (always `BRL`) -- never a
  formatted currency string.
- A blank cell means the value is genuinely absent for that row (not `0`
  or `"N/A"`).

## Golden truth is for evaluation only

`examples/golden_truth/*.json` documents what this generator intentionally
planted (or intentionally did not plant) in each dataset, with enough
detail (`id`, `expected`, `severity`, `description`, and a `metric` block
with the concrete computed values and affected `deal_id`s) for a test
suite to check a detector's output against a known answer.

**No component of the analysis pipeline may read these files at analysis
time.** They exist purely so tests and evaluations can verify, after the
fact, that a detector reached the right conclusion for the right reason
-- never as an input the detector consults while reasoning about a
dataset. See `docs/architecture/overview.md` for why the analysis
pipeline must never depend on knowing the "answer" in advance.

## Reproducibility

Every dataset is generated from a `random.Random(seed)` instance seeded
once per dataset, with all cohort *counts* (how many deals go in each
stage/status/anomaly bucket) fixed by configuration rather than sampled.
Running `python -m scripts.generate_demo_data --seed 42` twice produces
byte-identical CSV and JSON output; a different seed changes the specific
names, dates, and amounts but not which anomalies are present or how
strongly they're expressed.
