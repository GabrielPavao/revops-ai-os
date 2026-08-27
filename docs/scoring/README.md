# Pipeline Health Score (BUILD 6)

Implemented in `packages/revops_core/scoring/`.

## Purpose

BUILD 4 answered "is this data trustworthy?" BUILD 5 answered "given
trustworthy data, what are the actual numbers?" BUILD 6 answers the next
question: **given those numbers, how healthy is this pipeline, overall,
right now?**

```
CSV
  v
BUILD 3 Ingestion          (ingestion.CSVIngestor)
  v
CRDM                       (models.RevenueDataset)
  v
BUILD 4 Data Quality        (validation.validate_revenue_dataset)   [optional]
  v
DataQualityReport
  v
BUILD 5 Metrics Engine      (metrics.calculate_metrics)
  v
MetricsReport
  v
BUILD 6 Pipeline Health      (scoring.calculate_pipeline_health)
  v
PipelineHealthResult
  |-- score / classification / status
  |-- confidence_score / confidence_classification (independent of score)
  |-- score_coverage
  |-- dimensions -- one DimensionScore per HealthDimension
  v
Future Detection Engine (BUILD 7+)
```

**A score without evidence is decoration.** Every number this package
produces is traceable end to end:

```
SOURCE DATA -> METRIC -> BASELINE/RULE -> DIMENSION SCORE -> WEIGHT -> PIPELINE HEALTH SCORE
```

No LLM calculates or modifies any part of the score. Every dimension
score, baseline, weight, confidence figure, and the overall score are
plain deterministic functions of `RevenueDataset` / `DataQualityReport` /
`MetricsReport` -- the same dataset always produces the exact same
`PipelineHealthResult`.

## Why this is not an industry benchmark

The classification bands (`STRONG` / `HEALTHY` / `ATTENTION` / `HIGH_RISK`
/ `CRITICAL`) are classifications of *RevOps AI OS's own internal scoring
model* -- a fixed way of dividing this project's own 0-100 scale into five
labeled bands. They are **not** a claim that "70+ is what good B2B pipelines
look like industry-wide." No dimension in this package compares a
company's numbers against an external benchmark, published survey, or
industry rule of thumb (e.g. no "3x pipeline coverage" or ">30 days
aging is bad"). Every comparison is either against the company's own
historical behavior, its own current internal distribution, or --
only when nothing internal exists -- a documented, non-benchmark
heuristic. See [Baseline hierarchy](#baseline-hierarchy) below.

## What BUILD 6 does NOT own

Business anomaly/finding detection ("proposal bottleneck", "outbound is
deteriorating"), root-cause hypotheses, recommendations, estimated revenue
impact, Pipeline Doctor, LLM interpretation, external benchmarks, CRM
integrations, or the frontend. BUILD 6 measures and scores *health
dimensions*; it never labels anything a finding, a bottleneck, or a
recommendation. That judgment is BUILD 7's. Every `DimensionScore.explanation`
is a plain statement of what was measured and how -- `tests/test_pipeline_health.py`
asserts none of them contain business-judgment language.

## Dimensions

| Dimension | Original weight | What it measures |
|---|---|---|
| `PROGRESSION_HEALTH` | 25% | Win-rate and closed-deal-count trend, recent 90 days vs. previous 90 days. |
| `AGING_HEALTH` | 20% | Share of OPEN deals whose stage aging / activity age exceeds this dataset's own internal median for that measure. |
| `CLOSE_DATE_RELIABILITY` | 15% | Share of OPEN deals that are overdue and/or imply an unrealistically short cycle vs. the company's own historical average sales cycle. |
| `PIPELINE_SUFFICIENCY` | 15% | Open pipeline value vs. a revenue target -- **always `NOT_SCORED` in v1** (no target exists in the data model). |
| `CONCENTRATION_HEALTH` | 10% | Top-5 open-pipeline share vs. an even split across all OPEN deals. |
| `VELOCITY_HEALTH` | 10% | Sales-cycle and revenue-won trend, recent 90 days vs. previous 90 days. |
| `DATA_RELIABILITY` | 5% | BUILD 4's own overall Data Quality Score, reused verbatim. |

Weights are declared once in `scoring/dimension.py::ORIGINAL_WEIGHTS` and
sum to exactly `1.00` (asserted at import time).

### PROGRESSION_HEALTH

Win-rate trend (BUILD 5's `win_loss.calculate_win_rate`) and closed-deal-count
trend, both compared recent-90-days vs. previous-90-days by `closed_at`
(`PERIOD_COMPARISON`). **True stage-to-stage conversion is never computed**:
the CRDM (`models.Deal`) retains only a deal's current stage and
`stage_entered_at`, not a full transition history, so "what fraction of
deals that entered Proposal ever reached Negotiation" cannot be
reconstructed from BUILD 1-5's data -- inventing it would fabricate
history the CRDM doesn't contain. When neither trend has enough data in
both comparison windows, this dimension falls back to the plain all-time
win rate as a `HEURISTIC` level (no comparator, lower confidence ceiling).
`NOT_SCORED` only when there are no WON/LOST deals at all.

### AGING_HEALTH

No fixed day threshold is used. Each OPEN deal's stage aging is compared
against *that same stage's own* current median dwell time (reusing BUILD
5's M010 per-stage evidence); activity age is compared against the
dataset's own overall median activity age. A deal more than 2x its
relevant internal median is an "aging outlier." `INTERNAL_DISTRIBUTION`
baseline. `NOT_SCORED` when no OPEN deal has a usable `stage_entered_at`
or `last_activity_at`.

### CLOSE_DATE_RELIABILITY

Two measurable facts, blended 50/50 when both are available:

1. **Overdue share** -- OPEN deals whose `expected_close_date` has already
   passed `reference_date`. A plain fact, not a heuristic.
2. **Feasibility** -- an OPEN deal whose implied cycle
   (`expected_close_date - created_at`) is under half the company's own
   historical average sales cycle (BUILD 5's M009, from actual WON deals)
   is expecting to close unrealistically fast by its own standards.
   `HISTORICAL` baseline.

When M009 has no usable evidence, this dimension still scores from the
overdue share alone (`HEURISTIC`, lower confidence) rather than going
unscored. This dimension never predicts whether any specific deal *will*
close -- only how reliable the current expectations look.

### PIPELINE_SUFFICIENCY

**Always `NOT_SCORED` in v1.** No `Deal`, `DatasetMetadata`, or any other
BUILD 0-5 structure carries a revenue target, and open pipeline value alone
(`M001`) is not a substitute for sufficiency -- a number means nothing
without something to measure it against. `calculate_pipeline_health(...,
pipeline_target=...)` accepts a target as forward-compatible plumbing for
a future build, but even when one is supplied, v1 has no internal
historical baseline for "what coverage ratio is healthy" (that requires
historical target-vs-outcome data no dataset here has ever recorded), and
inventing a coverage-ratio threshold would itself be an external benchmark.

### CONCENTRATION_HEALTH

There is no prior-period concentration snapshot to compare against
(concentration is a point-in-time property of currently-OPEN deals, not
an accumulating closed-deal outcome), so this dimension always uses a
`HEURISTIC` baseline when scored: the actual top-5 share (BUILD 5's M012)
compared against the share 5 deals would hold under a perfectly even
split across all N OPEN deals -- self-referential to the dataset's own
deal count, never an external concentration benchmark. `NOT_SCORED` at 5
or fewer OPEN deals (top-5 share is 100% by construction and not a
meaningful signal at that size).

### VELOCITY_HEALTH

Sales-cycle trend (shorter is better) and revenue-won trend (higher is
better), both `PERIOD_COMPARISON`. Unlike `PROGRESSION_HEALTH`, this
dimension has **no heuristic fallback**: a plain sales-cycle-in-days or
revenue-won-in-currency number has no natural 0-100 scale without
inventing an external benchmark (a target cycle length, a target revenue
figure). When neither trend is computable, the honest answer is
`NOT_SCORED`, not a fabricated heuristic.

### DATA_RELIABILITY

Reuses `DataQualityReport.overall_score` verbatim -- **never recalculated
independently**. Classified `INTERNAL_DISTRIBUTION` because BUILD 4's
score is itself derived from this dataset's own finding-prevalence
distribution (a genuinely internal, data-derived computation), not a
period comparison or an externally borrowed rule of thumb. `NOT_SCORED`
when no `DataQualityReport` was supplied.

## Baseline hierarchy

Every dimension score states which kind of evidence backed it
(`scoring.baseline.BaselineType`), tried in this preference order and only
falling further down when the stronger evidence genuinely doesn't exist:

| Baseline | Preference | Example |
|---|---|---|
| `HISTORICAL` | 1 (highest) | Company's own all-time actual sales cycle (M009) used to judge close-date feasibility. |
| `PERIOD_COMPARISON` | 2 | Win rate in the last 90 days vs. the 90 days before that. |
| `INTERNAL_DISTRIBUTION` | 3 | A stage's own current median dwell time as the yardstick for that stage's aging outliers. |
| `HEURISTIC` | 4 | Top-5 share vs. an even split across N OPEN deals; plain win rate with no comparator. |
| `UNAVAILABLE` | 5 (lowest) | No defensible evidence exists -- the dimension is `NOT_SCORED`. |

No dimension ever falls back to a fixed external industry benchmark. If
nothing above `UNAVAILABLE` applies, the honest answer is `NOT_SCORED`,
never a borrowed number.

## Dynamic weighting

A `NOT_SCORED` dimension is **never** assigned a score of zero -- that
would silently punish the overall score for a data gap. Instead its
`original_weight` is redistributed proportionally across the dimensions
that were scored (`scoring.weighting.redistribute_weights`):

```
effective_weight = original_weight / sum(original_weight for every SCORED dimension)
```

Worked example (`demo-b2b-healthy.csv`): `PIPELINE_SUFFICIENCY` (15%) is
`NOT_SCORED`; the other six dimensions' original weights sum to 85%, so
each keeps `original_weight / 0.85` as its `effective_weight` --
`PROGRESSION_HEALTH` goes from 25% to `25/85 = 29.41%`, and all six scored
dimensions' effective weights now sum to exactly 100%.

Every `DimensionScore` exposes both `original_weight` and `effective_weight`
so a caller can always see the redistribution that happened.

## Score coverage

`PipelineHealthResult.score_coverage` is the fraction (0-1) of the
*original* weight schedule that was genuinely scored -- computed once,
before any redistribution. If it falls below `MIN_SCORE_COVERAGE` (60%),
`calculate_pipeline_health` does not produce an aggregate score at all:

```python
result.status                     # PipelineHealthStatus.INSUFFICIENT_DATA
result.score                      # None
result.classification             # None
result.insufficient_data_reason   # explains why
result.dimensions                 # still populated -- per-dimension detail survives
```

Per-dimension results are always returned, even when the aggregate is
`INSUFFICIENT_DATA` -- a future Detection Engine (BUILD 7) can still
consume whatever individual dimensions *were* scorable.

## Classification

```
85-100  STRONG
70-84   HEALTHY
50-69   ATTENTION
30-49   HIGH_RISK
0-29    CRITICAL
```

Classifications of this project's own internal scoring model -- see
[Why this is not an industry benchmark](#why-this-is-not-an-industry-benchmark).
`scoring.result.classify_health` implements the exact boundaries above.

## Confidence model

**Confidence and the health score are independent axes.** A bad health
score can be reported with high confidence (plenty of clean, historical
evidence says pipeline really is unhealthy); a good health score can be
reported with low confidence (the data barely supports the number).

### Per-dimension confidence

Each `DimensionScore.confidence` (0-100) is that dimension's baseline-type
ceiling, tempered by how much data backed it:

| Baseline | Confidence ceiling |
|---|---|
| `HISTORICAL` | 100 |
| `PERIOD_COMPARISON` | 90 |
| `INTERNAL_DISTRIBUTION` | 80 |
| `HEURISTIC` | 60 |
| `UNAVAILABLE` | 0 |

`sample_size_factor(n)` (reusing BUILD 5's own `SamplePolicy` thresholds,
never inventing new ones) scales that ceiling down for a thin sample:
`0` at `n<=0`, linearly `0.0 -> 0.3` below `insufficient_below` (5),
`0.3 -> 0.85` up to `limited_below` (30), `0.85 -> 1.0` up to 100, and
`1.0` from 100 records up. `confidence = ceiling * sample_size_factor(n)`.
This is what makes a heuristic-only dimension, a small sample, or a
missing historical baseline all **lower the ceiling a score can reach**,
exactly as the BUILD 6 spec requires -- transparently, never opaquely.

### Overall confidence

`PipelineHealthResult.confidence_score` (0-100) is a weighted sum of six
components:

| Component | Weight | Source |
|---|---|---|
| Data Completeness | 25% | BUILD 4's `QualityDimension.COMPLETENESS` score (or a P0+P1 population-rate proxy if no `DataQualityReport` was supplied). |
| Data Validity | 20% | BUILD 4's `QualityDimension.VALIDITY` score (same proxy fallback). |
| Sample Size | 20% | `100 * sample_size_factor(record_count)`. |
| Historical Depth | 15% | How much of the 180-day span (2x the 90-day trend window) between the earliest `created_at` and `reference_date` this dataset actually covers. |
| Signal Strength | 15% | Weighted average of per-dimension confidence across dimensions that were actually `SCORED`, weighted by original weight. |
| Mapping Confidence | 5% | Fraction of P0+P1 fields BUILD 3 actually mapped to a source column (or a population-rate proxy if no mapping coverage was supplied). |

```
80-100  HIGH
60-79   MEDIUM
0-59    LOW
```

Every component score and its weighted contribution are exposed via
`PipelineHealthResult.confidence_components` -- never a single opaque number.

## Heuristic fallbacks

A `HEURISTIC` baseline is only ever used when the preceding, stronger
baselines (`HISTORICAL`, `PERIOD_COMPARISON`, `INTERNAL_DISTRIBUTION`)
genuinely have no evidence to offer -- never as a matter of convenience.
Every heuristic used in v1 is documented, self-contained, and never
borrows an external number:

- `PROGRESSION_HEALTH`'s plain-win-rate fallback (no comparator available).
- `CLOSE_DATE_RELIABILITY`'s overdue-share-only fallback (no M009 evidence).
- `CONCENTRATION_HEALTH`'s uniform-distribution comparison (no
  prior-period concentration exists to compare against at all).

`VELOCITY_HEALTH` and `PIPELINE_SUFFICIENCY` deliberately have **no**
heuristic fallback: a plain currency or day-count figure has no natural
0-100 scale without inventing a benchmark, so the honest answer there is
`NOT_SCORED`, never a fabricated formula.

## Insufficient data

Two independent "give up honestly" gates exist:

1. **Per-dimension**: any dimension without a defensible baseline is
   `NOT_SCORED` (see [Baseline hierarchy](#baseline-hierarchy)), never
   forced to a heuristic or a zero.
2. **Aggregate**: if less than 60% of the *original* weight schedule could
   be scored, no overall score is produced at all -- see
   [Score coverage](#score-coverage).

## Methodology version

`SCORING_METHODOLOGY_VERSION = "pipeline-health-v1.0"`, mirroring
`CRDM_SCHEMA_VERSION` / `DQ_SCHEMA_VERSION` / `METRICS_SCHEMA_VERSION`.
Bump it whenever a dimension's formula, a weight, a baseline rule, or a
classification/confidence band changes in a way that would make two code
versions produce different numbers for the same input.

## Explainability: worked score reconstruction

`PipelineHealthResult.explain()` proves, programmatically, that:

```
score == sum(dimension.score * dimension.effective_weight)   for every SCORED dimension
```

Worked example, `demo-b2b-healthy.csv` (`reference_date=2026-06-30`):

| Dimension | score | effective_weight | contribution |
|---|---|---|---|
| PROGRESSION_HEALTH | 92.80 | 0.2941 | 27.29 |
| AGING_HEALTH | 98.46 | 0.2353 | 23.17 |
| CLOSE_DATE_RELIABILITY | 56.92 | 0.1765 | 10.05 |
| PIPELINE_SUFFICIENCY | NOT_SCORED | 0.0000 | 0.00 |
| CONCENTRATION_HEALTH | 86.19 | 0.1176 | 10.14 |
| VELOCITY_HEALTH | 76.57 | 0.1176 | 9.01 |
| DATA_RELIABILITY | 100.00 | 0.0588 | 5.88 |
| **Total** | | **1.0000** | **85.54** |

`result.score == 85.54`, `result.reconstructed_score() == Decimal("85.5364...")`
(rounds to the same 85.54) -- computed independently from `result.dimensions`
alone, with no hidden adjustment anywhere in between.

## Public API

```python
from revops_core.scoring import calculate_pipeline_health

result = calculate_pipeline_health(
    dataset,
    metrics_report,            # BUILD 5's MetricsReport
    quality_report=dq_report,  # BUILD 4's DataQualityReport, optional but recommended
    reference_date=date(2026, 6, 30),
    pipeline_target=None,      # forward-compatible plumbing; see PIPELINE_SUFFICIENCY
)

result.score                  # 0-100, or None if INSUFFICIENT_DATA
result.classification         # HealthClassification, or None
result.status                 # PipelineHealthStatus
result.confidence_score        # 0-100, independent of `score`
result.confidence_classification
result.confidence_components  # per-component breakdown
result.score_coverage         # fraction of original weight actually scored
result.dimensions             # tuple[DimensionScore, ...]
result.explain()              # programmatic score-reconstruction audit
result.to_dict()              # fully JSON-serializable
```

## Limitations

- **PIPELINE_SUFFICIENCY is always `NOT_SCORED` in v1** -- there is no
  revenue target anywhere in the current data model. This is a real gap,
  not a bug: it is documented, not silently hidden or faked.
- **PROGRESSION_HEALTH cannot use true stage-conversion history** -- the
  CRDM does not retain it. If a future build adds stage-transition
  logging, this dimension should be revisited (and the methodology
  version bumped).
- **CONCENTRATION_HEALTH has no historical comparison available in v1** --
  concentration is a point-in-time property with no natural "previous
  period" to compare against under the current data model.
- **Confidence is a deterministic proxy, not a statistical guarantee** --
  no p-values, confidence intervals, or significance tests are computed
  anywhere in this package (consistent with BUILD 5's own
  `SamplePolicy`, which this package reuses rather than reinvents).
- **This score is diagnostic, not predictive** -- it never forecasts
  whether pipeline will hit a number, and it never states that any
  specific deal will or won't close.
