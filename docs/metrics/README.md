# Deterministic Revenue Metrics Engine (BUILD 5)

Implemented in `packages/revops_core/metrics/`.

## Purpose

BUILD 4 answered "is this data trustworthy enough to analyze?" BUILD 5
answers the next question: **given trustworthy (or partially trustworthy)
data, what are the actual numbers?**

```
CSV
  v
BUILD 3 Ingestion         (ingestion.CSVIngestor)
  v
CRDM                      (models.RevenueDataset)
  v
BUILD 4 Data Quality       (validation.validate_revenue_dataset)   [optional]
  v
DataQualityReport
  v
BUILD 5 Metrics Engine     (metrics.calculate_metrics)
  v
MetricsReport
  |-- one MetricResult / BreakdownMetricResult per metric ID (M001-M024)
  v
Future Pipeline Health Score (BUILD 6+)
```

## Metric philosophy

> LLMs explain. **The engine calculates.**

Every metric in this package:

- has an explicit, documented mathematical definition (see the
  [catalog](#metric-catalog-m001-m024) below and `registry.py`'s
  `formula` field);
- is **deterministic** -- the same `RevenueDataset` and the same
  `reference_date` always produce the exact same `MetricsReport`, byte
  for byte;
- exposes its `numerator`/`denominator` whenever it's a ratio, and its
  `sample_size` always;
- distinguishes a **real zero** from **no data** -- see
  [Zero vs. no data](#zero-vs-no-data);
- never silently invents a missing value (an average over zero records
  is `None`, not `0`; a rate with a zero denominator is `None`, not `0`
  or `1`);
- respects BUILD 4's analysis readiness where relevant, without
  duplicating BUILD 4's own reasoning -- see
  [Interaction with BUILD 4](#interaction-with-build-4).

BUILD 5 does **not** compute a health score, detect anomalies, generate
findings or recommendations, run a Pipeline Doctor, forecast anything, or
involve an LLM. Those are BUILD 6+; BUILD 5 is the deterministic layer
they consume.

## The `MetricResult` contract

Every metric returns a `MetricResult` (a single number) or a
`BreakdownMetricResult` (one `MetricResult`-shaped `SegmentValue` per
distinct value of a dimension -- owner, source, segment, or stage), never
a bare number. See `result.py` for the full field list; the load-bearing
ones:

| Field | Meaning |
|---|---|
| `value` | The headline number, or `None` if it cannot be responsibly computed. |
| `numerator` / `denominator` | Populated for any ratio (a rate, an average, a share); `None` otherwise. |
| `sample_size` | How many records support `value`. Always populated when meaningful. |
| `status` | `AVAILABLE` / `LIMITED` / `INSUFFICIENT_DATA` -- see below. |
| `period` / `comparison_period` | The explicit date range(s) this result was computed over, or `None` for an unwindowed, all-time result. |
| `previous_value` / `delta_absolute` / `delta_relative` | Populated only when this result came from a period comparison (`comparison.py`). |
| `dimensions` | The filter/group-by context, e.g. `{"owner": "Ana"}`. |
| `required_fields` | The CRDM fields this metric depends on (from the registry). |
| `warnings` | Human-readable caveats -- thin samples, missing fields, BUILD 4 readiness degradation. |
| `evidence` | Extra structured detail (e.g. a per-stage breakdown for M010). Always additive, never required to interpret `value`. |

### Status vocabulary

```
AVAILABLE            computed from a reliable sample, no relevant BUILD 4 degradation
LIMITED              computed, but from a thin sample and/or over materially incomplete data
INSUFFICIENT_DATA    cannot be responsibly computed at all
```

A closed set, mirroring BUILD 4's `ReadinessStatus`. Two independent
reasons to distrust a result (a thin sample *and* a BUILD 4 warning, say)
combine by taking the worse of the two (`result.worse_status`) -- neither
ever silently overrules the other in the optimistic direction.

### Zero vs. no data

**A numeric zero is never used to represent missing or insufficient
data.** Concretely:

- `RevenueDataset` with 0 OPEN deals -> M001 (Open Pipeline Value) is
  `AVAILABLE`, `value=Decimal("0")`, `sample_size=0`. There genuinely is
  no open pipeline; that is a real, exact answer, not a gap.
- The same dataset's M003 (Average Open Deal Size) is `INSUFFICIENT_DATA`,
  `value=None`. An average over zero records is undefined -- reporting
  `0` would fabricate a number that was never computed.
- M005 (Win Rate) with 0 WON+LOST deals is `INSUFFICIENT_DATA`,
  `value=None`, `denominator=0`. Not `0%`, not `100%` -- there is no rate
  to report.

Sums and counts over an exact, fully-known population (all currently
OPEN deals, all WON deals in a period) are always well-defined, even at
`n=0` -- they're never "estimates" of something bigger. Averages, medians,
and rates *are* subject to the minimum-sample policy below, because a
"typical value" or "probability" computed from a handful of records
deserves a different trust label than one computed from a hundred.

## Reference date

Every date-relative metric (stage aging, activity age, and any windowed
period) is computed against an explicit `reference_date` -- **never**
`date.today()`. `calculate_metrics(dataset, reference_date=...)` accepts
one directly; when omitted, it falls back to BUILD 4's own deterministic
inference (`resolve_reference_date`): `dataset.metadata.reference_date`
if set, else the latest backward-looking date (`created_at`,
`stage_entered_at`, `closed_at`, `last_activity_at`) observed anywhere in
the dataset. If neither is available (an empty dataset), `reference_date`
is `None` and every metric that needs it reports `INSUFFICIENT_DATA`
rather than guessing. This is what makes BUILD 5 reproducible: the same
file always produces the same numbers, regardless of when the code runs.

## Time windows & comparisons

`timewindow.Period` is a plain `(start, end, label)` date range, always
built from an explicit `reference_date`:

```python
from revops_core.metrics import last_n_days, previous_n_days

current  = last_n_days(reference_date, 30)      # the 30 days ending on reference_date
previous = previous_n_days(reference_date, 30)  # the 30 days immediately before that, no gap/overlap
```

Any period-aware metric function (`calculate_revenue_won`,
`calculate_win_rate`, `calculate_sales_cycle` -- each accepts a `period=`
keyword, filtering by the field the metric is naturally windowed on:
`closed_at`) can be compared current-vs-previous with one reusable
helper:

```python
from revops_core.metrics import compare_over_periods
from revops_core.metrics.catalog import win_loss

result = compare_over_periods(win_loss.calculate_win_rate, deals, current, previous)
result.value             # current-period win rate
result.previous_value    # previous-period win rate
result.delta_absolute    # current - previous
result.delta_relative    # (current - previous) / previous, or None
```

`MetricsReport`'s M018 (Revenue Won) uses exactly this mechanism when
`calculate_metrics(..., revenue_window_days=N)` is passed; without it,
M018 sums all WON deals with no time filter.

**Zero-previous is handled explicitly**: if the previous period's value
is `0`, `delta_absolute` is still reported (`current - 0` is
well-defined), but `delta_relative` is `None` -- "percent change from
zero" has no finite, non-misleading answer, so BUILD 5 never fabricates
one. A warning explains why.

## Segmentation

`filters.Dimension` is a small, closed enum: `OWNER`, `SOURCE`,
`SEGMENT`, `STAGE`. `filters.group_by_dimension(deals, dimension)` groups
any deal sequence by one of them; deals missing that dimension are
excluded from every group and counted separately
(`filters.missing_dimension_count`) so a breakdown can report its own
coverage rather than silently dropping records. Adding a fifth dimension
in the future means adding one enum member and wiring it into
`filters.dimension_value` -- not building an OLAP layer.

## Minimum sample policy

`sample_policy.SamplePolicy` is a simple, deterministic, **non-statistical**
rule (`sample_policy.py`) -- no confidence intervals, no p-values, no
significance testing anywhere in BUILD 5:

```
sample_size <  5   ->  INSUFFICIENT_DATA
5 <= sample_size < 30  ->  LIMITED
sample_size >= 30  ->  AVAILABLE
```

Applied to every rate (win rate, loss rate, and their by-owner/source/
segment breakdowns) and every average/median computed over a sample
whose size varies with the data (deal size, sales cycle, stage aging,
activity age, concentration). **Not** applied to sums/counts over an
exact, fully-enumerated population (open pipeline value/count, revenue
won, closed deal counts, pipeline-by-dimension totals) -- those are exact
regardless of how many records they're computed over.

The policy is a constructor argument to `calculate_metrics(...,
sample_policy=SamplePolicy(insufficient_below=10, limited_below=50))`,
so a caller can tighten or loosen it without touching any metric's code.

## Interaction with BUILD 4

`calculate_metrics(dataset, quality_report=dq_report, ...)` is optional
but recommended. When supplied, each metric bridges the corresponding
BUILD 4 `AnalysisReadiness` verdict (`readiness_bridge.py`) into its own
status, taking the **worse** of its own sample-based status and BUILD 4's:

| BUILD 4 readiness | Bridged to |
|---|---|
| `GOOD` | no change |
| `LIMITED` | `MetricStatus.LIMITED` (or worse, if already worse) |
| `INSUFFICIENT` | `MetricStatus.INSUFFICIENT_DATA` |

This is additive, not a re-implementation: BUILD 5 never re-derives "is
this field populated enough" from scratch, it asks BUILD 4. Every metric
family maps to the `AnalysisFamily` its calculation actually depends on
(e.g. M010/M024 -> `STAGE_AGING`, M015/M020 -> `SOURCE_PERFORMANCE`), and
BUILD 5 works standalone (sample-size-based status only) when no
`DataQualityReport` is supplied.

Worked examples (also covered by `tests/test_metrics.py`):

- **Missing `source`** does not block M001 (Open Pipeline Value) -- it
  doesn't depend on `source` at all -- but degrades M015/M020 (pipeline/
  win-rate by source) once the missing share becomes material, with the
  exact missing count reported in `evidence`.
- **Missing `stage_entered_at`** degrades M010/M024 (stage aging) but
  never touches M005 (Win Rate), which doesn't depend on it.
- **Too few closed deals** makes M005 (Win Rate) `LIMITED` or
  `INSUFFICIENT_DATA` via the sample policy alone, with or without a
  `DataQualityReport` -- a win rate from one closed deal is never
  presented as equivalent to one from a hundred.

## Metric catalog (M001-M024)

The authoritative, machine-readable version of this table is
`registry.METRIC_REGISTRY` (`get_metric_definition("M005")`, etc.) --
every `MetricResult`'s `name`/`unit`/`required_fields` is read from there,
never hardcoded a second time in the calculation code.

| ID | Name | Formula | Denominator | Unit |
|---|---|---|---|---|
| M001 | Open Pipeline Value | `sum(amount)` for OPEN deals | -- | currency |
| M002 | Open Deal Count | `count()` for OPEN deals | -- | count |
| M003 | Average Open Deal Size | M001 / M002 | open deal count | currency |
| M004 | Median Open Deal Size | `median(amount)` for OPEN deals | -- | currency |
| M005 | Win Rate | `WON / (WON + LOST)` | WON + LOST (never OPEN) | ratio |
| M006 | Loss Rate | `LOST / (WON + LOST)` | WON + LOST | ratio |
| M007 | Average Won Deal Size | `mean(amount)` for WON deals | WON deal count | currency |
| M008 | Median Won Deal Size | `median(amount)` for WON deals | -- | currency |
| M009 | Sales Cycle | `closed_at - created_at` for WON deals | WON deals with both dates | days |
| M010 | Stage Aging | `reference_date - stage_entered_at` for OPEN deals | OPEN deals with `stage_entered_at` | days |
| M011 | Activity Age | `reference_date - last_activity_at` for OPEN deals | OPEN deals with `last_activity_at` | days |
| M012 | Pipeline Concentration | `sum(top-N amounts) / M001`, N in (1, 3, 5) | M001 | ratio |
| M013 | Pipeline by Stage | M001/M002 grouped by `stage` | -- | currency |
| M014 | Pipeline by Owner | M001/M002 grouped by `owner` | -- | currency |
| M015 | Pipeline by Source | M001/M002 grouped by `source` | -- | currency |
| M016 | Pipeline by Segment | M001/M002 grouped by `segment` | -- | currency |
| M017 | Closed Deals | `count(WON)`, `count(LOST)`, total | -- | count |
| M018 | Revenue Won | `sum(amount)` for WON deals with `closed_at` in a period | -- | currency |
| M019 | Win Rate by Owner | M005 grouped by `owner` | per-owner WON+LOST | ratio |
| M020 | Win Rate by Source | M005 grouped by `source` | per-source WON+LOST | ratio |
| M021 | Win Rate by Segment | M005 grouped by `segment` | per-segment WON+LOST | ratio |
| M022 | Sales Cycle by Owner | M009 grouped by `owner` | per-owner usable WON | days |
| M023 | Sales Cycle by Source | M009 grouped by `source` | per-source usable WON | days |
| M024 | Stage Aging by Owner | M010 grouped by `owner` | per-owner OPEN with `stage_entered_at` | days |

Two formulas the spec calls out explicitly, verbatim:

```
WIN RATE = WON / (WON + LOST)
SALES CYCLE = closed_at - created_at, for WON deals   (never expected_close_date)
```

## Public API

```python
from datetime import date
from revops_core.ingestion import CSVIngestor
from revops_core.validation import validate_ingestion_result
from revops_core.metrics import calculate_metrics

result = CSVIngestor().ingest("deals.csv")
dq_report = validate_ingestion_result(result)

report = calculate_metrics(
    result.dataset,
    quality_report=dq_report,           # optional, but enables BUILD 4 integration
    reference_date=date(2026, 6, 30),   # optional, falls back to deterministic inference
    revenue_window_days=30,             # optional, enables M018's period comparison
)

report.get("M005")            # MetricResult -- win rate
report.get("M014")            # BreakdownMetricResult -- pipeline by owner
report.status_counts()        # {AVAILABLE: n, LIMITED: n, INSUFFICIENT_DATA: n}
report.to_dict()              # fully JSON-serializable
```

`MetricsReport` is the one object a future Pipeline Doctor (BUILD 6+)
consumes -- it recalculates nothing; it reads `MetricResult`/
`BreakdownMetricResult` objects that already carry their own reliability
signal.

## What BUILD 5 does NOT own

Pipeline Health Score, anomaly/business detection (proposal bottlenecks,
owner bottlenecks, win-rate or sales-cycle *deterioration* as a labeled
finding), Pipeline Doctor, forecasting, LLM interpretation, CRM
integrations, or the frontend. BUILD 5 *measures* -- e.g. it will happily
report that the top 5 OPEN deals hold 40% of pipeline value, or that a
recent win rate is lower than a historical one -- but it never labels
either one an "anomaly," a "bottleneck," or a "recommendation." That
judgment is BUILD 7's.
