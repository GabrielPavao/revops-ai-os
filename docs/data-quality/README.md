# Data Quality & Validation Engine (BUILD 4)

Implemented in `packages/revops_core/validation/`.

## Purpose

BUILD 2 defined the CRDM (what a `Deal` looks like once it's normalized).
BUILD 3 built the first real producer of that shape (CSV ingestion). Both
were deliberately permissive: a `Deal` with `expected_close_date` before
`created_at`, or a duplicated `deal_id`, is fully constructible and fully
ingestible -- catching that was explicitly left to a later stage.

BUILD 4 is that stage. It answers two separate questions about an already
structurally-valid `RevenueDataset`:

1. **What is wrong with the data?** -- a list of `DataQualityFinding`s,
   never a silent repair. `expected_close_date < created_at` stays
   exactly as ingested; it becomes a finding, not a fixed value.
2. **What analyses can safely be performed with what's available?** -- an
   `AnalysisReadiness` verdict (`GOOD` / `LIMITED` / `INSUFFICIENT`) for
   each of eight named analysis families, so a future metrics/detection
   build (BUILD 5+) knows what it can trust before it computes anything.

```
CSV
  v
BUILD 3 Ingestion        (ingestion.CSVIngestor)
  v
CRDM                     (models.RevenueDataset)
  v
BUILD 4 Data Quality      (validation.validate_revenue_dataset /
                            validation.validate_ingestion_result)
  v
DataQualityReport
  |-- findings              (what's wrong)
  |-- overall_score / dimension_scores
  |-- field_coverage         (mapped vs. populated)
  `-- analysis_readiness     (what can safely be analyzed)
  v
Future Metrics Engine (BUILD 5+)
```

## What BUILD 4 does NOT own

Revenue metrics, win-rate analysis, pipeline scoring, anomaly/business
detection (proposal bottlenecks, owner bottlenecks, pipeline
concentration, sales-cycle or win-rate deterioration), Pipeline Doctor,
LLM interpretation, recommendations, or CRM integrations. Those all
consume a `DataQualityReport`; none of them are produced by one. See
[Boundary: ingestion vs. data quality vs. business detection](#boundary-ingestion-vs-data-quality-vs-business-detection)
for exactly where the line falls, including on BUILD 1's own synthetic
"problematic" dataset.

## Quality dimensions

Every rule is tagged with exactly one `QualityDimension`
(`validation/dimension.py`), so dimension scores are a strict partition
of findings -- never overlapping, never ad hoc.

| Dimension | Question it answers |
|---|---|
| **COMPLETENESS** | Is data present where it should be? |
| **VALIDITY** | Does a present value obey the constraint its own field implies? |
| **CONSISTENCY** | Do two or more fields on the same record agree with each other? |
| **UNIQUENESS** | Does each record represent one real deal, exactly once? |
| **TIMELINESS** | Are dates plausible relative to the dataset's own "as of" reference point? |

No sixth dimension was needed -- every rule below fits cleanly into one
of these five.

## Rule reference

Every rule lives in `validation/rules/`, grouped one module per
dimension. A rule is a plain function (`evaluate(ctx: RuleContext) ->
list[DataQualityFinding]`) registered once in `validation/rules/__init__.py`
-- see [Adding a rule](#adding-a-rule).

| Rule ID | Dimension | Field(s) | What it detects |
|---|---|---|---|
| DQ001 | UNIQUENESS | `deal_id` | Specific `deal_id` values shared by more than one record. |
| DQ002 | CONSISTENCY | `expected_close_date` | `expected_close_date` earlier than `created_at`. |
| DQ003 | CONSISTENCY | `closed_at` | `closed_at` earlier than `created_at`. |
| DQ004 | COMPLETENESS | (P0, any) | Rows rejected during ingestion for a missing/invalid required (P0) field. |
| DQ005 | COMPLETENESS | `source` | Missing-`source` rate. |
| DQ006 | COMPLETENESS | `owner` | Missing-`owner` rate. |
| DQ007 | COMPLETENESS | `last_activity_at` | Missing-`last_activity_at` rate. |
| DQ008 | COMPLETENESS | `stage_entered_at` | Missing-`stage_entered_at` rate. |
| DQ009 | VALIDITY | `amount` | Negative amount. |
| DQ010 | VALIDITY | `probability` | Out-of-range probability rejected upstream by the CRDM (see [DQ009 vs. DQ010](#dq009-vs-dq010)). |
| DQ011 | CONSISTENCY | `closed_at` | WON/LOST record with no `closed_at`. |
| DQ012 | CONSISTENCY | `closed_at` | OPEN record that unexpectedly has a `closed_at`. |
| DQ013 | TIMELINESS | `last_activity_at` | `last_activity_at` after the dataset's reference date. |
| DQ014 | TIMELINESS | `created_at` | `created_at` after the dataset's reference date. |
| DQ015 | TIMELINESS | (dataset) | Dataset *export* freshness -- see [DQ015 scope](#dq015-scope). |
| DQ016 | UNIQUENESS | `deal_id` | Aggregate `deal_id` uniqueness rate (health read, not a per-id list). |

Severity (`INFO` / `WARNING` / `ERROR` / `CRITICAL` -- a closed set,
`validation/severity.py`) is never fixed per rule. Each rule maps the
*fraction of records affected* to a severity via an ascending threshold
table (`severity_by_fraction`, `validation/rule.py`), documented at the
top of its own module. Two examples:

- DQ002/DQ003 (date-order contradictions): any occurrence is already
  wrong -> `WARNING` at any rate, `ERROR` above 5%, `CRITICAL` above 20%.
- DQ005-DQ008 (missing P1 field rate): some gap is normal for real CRM
  exports -> `INFO` up to 10%, `WARNING` up to 30%, `ERROR` above that.

A rule that finds nothing above its lowest threshold produces **no
finding at all** -- absence of a finding always means "checked, found
nothing worth reporting," never "not checked."

### DQ009 vs. DQ010

These look parallel (`amount >= 0`? `0 <= probability <= 1`?) but they
sit on opposite sides of the BUILD 2/BUILD 4 boundary, and BUILD 4 does
not duplicate a check BUILD 2 already enforces structurally:

- `Deal.amount` (`models/deal.py`) has **no** non-negativity constraint
  -- deliberately, so a negative amount is fully constructible and stays
  in the dataset. **DQ009 is a real, implemented check** over
  `RevenueDataset.deals`.
- `Deal.probability` **does** carry `Field(ge=0, le=1)`. An out-of-range
  value fails whole-record CRDM validation during ingestion and the row
  is rejected -- it can never exist in `RevenueDataset.deals` at all
  (see docs/ingestion/README.md#row-failures-vs-dataset-level-failure).
  **DQ010 cannot look for it in the dataset** because there is
  structurally nothing to find there. Instead, when an `IngestionResult`
  is available, DQ010 surfaces *how many rows were rejected upstream for
  this reason* -- always `INFO`, never affecting any score, because it
  is not a BUILD 4 defect, it is BUILD 4 being transparent about a
  BUILD 2 guarantee already having done its job.

### DQ015 scope

DQ015 judges **dataset (export) freshness** -- how old the file/extract
itself is (`DatasetMetadata.loaded_at`/`generated_at`) relative to its
own `reference_date` -- not deal freshness. "This CSV export is 6 months
old" is a data-quality concern (BUILD 4); "this OPEN deal hasn't been
touched in 6 months" is a business/pipeline-health question for a future
detection build, already partially explored by BUILD 1's "stale deals"
golden-truth scenario. `ACTIVITY_STALENESS` readiness (below) reports
whether *the data needed* for that future analysis is present -- it does
not perform the analysis itself.

## DQ004: the ingestion-boundary rule

Every other rule reads `RevenueDataset.deals`. DQ004 cannot: all P0
fields (`deal_id`, `stage`, `amount`, `status`, `created_at`,
`expected_close_date`) are non-optional on `Deal` itself, so a `Deal`
missing one of them cannot be constructed -- there is no such object for
a rule to inspect. The only place "a P0 field was missing/invalid" is
observable is at the ingestion boundary, as a row that never became a
`Deal` at all.

DQ004 therefore requires an `IngestionResult` (pass one via
`validate_revenue_dataset(dataset, ingestion_result=...)`, or use
`validate_ingestion_result(result)`) and counts rows rejected for a
reason naming a P0 field. Without an `IngestionResult`, DQ004 silently
produces no finding -- not because nothing was wrong, but because BUILD 4
cannot see far enough upstream to know.

## Scoring model

See `validation/scoring.py` for the full docstring; summarized here.

For every finding `f` (severity `s`, affected percentage `p` in
`[0, 100]`, or `100` for a finding describing the whole dataset rather
than a subset of records):

```
penalty(f) = SEVERITY_WEIGHT[s] * (p / 100)

SEVERITY_WEIGHT = {INFO: 0, WARNING: 3, ERROR: 8, CRITICAL: 20}
```

Penalties are summed per severity tier, and each tier's total is capped
before being subtracted from 100:

```
SEVERITY_CAP = {WARNING: 20, ERROR: 45, CRITICAL: 70}

score = 100 - min(raw_WARNING, 20) - min(raw_ERROR, 45) - min(raw_CRITICAL, 70)
score = clamp(score, 0, 100)
```

- **Prevalence-scaled, not flat per finding.** A single duplicated row in
  a 1,000-row dataset has `p ~= 0.1`, so even a `CRITICAL` finding barely
  moves the score. One bad row can never collapse the score by itself --
  this is the BUILD 4 spec's explicit requirement, and
  `test_score_penalty_scales_with_prevalence_not_flat_per_finding`
  (`tests/test_data_quality.py`) pins it down.
- **Per-tier caps, not one global cap.** `WARNING`-only findings can
  never drag the score below 80 (cap 20); a dataset would need pervasive
  `CRITICAL` problems (cap 70) stacked with `ERROR`/`WARNING` ones to
  reach 0. Structural/integrity problems always outweigh optional
  enrichment gaps, per the spec.
- **`INFO` never affects score** (weight 0) -- it is observational only
  (e.g. "reference date was inferred," "1 row rejected upstream for an
  out-of-range probability").

`dimension_scores()` (`validation/scoring.py`) applies the **identical**
formula independently to the subset of findings tagged with each
`QualityDimension`. A dimension score is never a weighted share of the
overall score -- it has one meaning regardless of what else is wrong
with the dataset.

## Field coverage

`validation.build_field_coverage(...)` (`validation/coverage.py`) reports,
per canonical field (P0/P1/P2), two genuinely different numbers that must
never be collapsed into one:

1. **`mapped`** -- did BUILD 3 find a source column for this field at
   all? Reused directly from `mapping.MappingCoverageReport` (BUILD 3),
   never re-derived. `None` when no `IngestionResult` was supplied
   (unknown, not assumed).
2. **`population_rate`** -- of the records that made it into the
   dataset, what percentage actually have a non-null value for this
   field? A field can be mapped and still mostly empty (the CRM's users
   just didn't fill it in); population rate captures that, mapping
   status does not.

`FieldCoverageReport.tier_average_population_rate("P1")` gives a quick
per-tier summary; `by_field()["owner"]` gives one field's full picture.

## Analysis readiness

`validation.assess_all(...)` (`validation/readiness.py`) evaluates eight
named analysis families against the dataset, independently:

`PIPELINE_VALUE`, `WIN_RATE`, `SALES_CYCLE`, `STAGE_AGING`,
`ACTIVITY_STALENESS`, `SOURCE_PERFORMANCE`, `OWNER_PERFORMANCE`,
`FORECASTING`.

Each family declares:

- **required fields** -- population below 50% (`INSUFFICIENT_POPULATION_RATE`)
  on any of these, or the field having no source column at all, makes the
  analysis `INSUFFICIENT`.
- **important fields** -- population below 90% (`LIMITED_POPULATION_RATE`)
  makes the analysis `LIMITED` (still usable, materially thinner).
- **relevant DQ rule IDs** -- a `CRITICAL` finding among these forces
  `INSUFFICIENT`; an `ERROR` forces (at least) `LIMITED`; a `WARNING`
  forces (at least) `LIMITED`.
- a **scope** per field: some fields are only evaluated over the
  subset of deals where they're expected to exist at all (e.g.
  `closed_at` is scoped to WON/LOST deals, not the whole dataset --
  a pipeline that's 80% OPEN should not be penalized for "low closed_at
  population" against deals that were never supposed to have one).

| Analysis | Required fields | Important fields | Relevant rules |
|---|---|---|---|
| PIPELINE_VALUE | `amount`, `status` | -- | DQ009, DQ001, DQ016 |
| WIN_RATE | `status` | `closed_at` (closed deals) | DQ011, DQ012, DQ001, DQ016 |
| SALES_CYCLE | `created_at`, `closed_at` (closed deals) | -- | DQ003, DQ011, DQ001, DQ016 |
| STAGE_AGING | `stage_entered_at` (OPEN deals) | -- | DQ008 |
| ACTIVITY_STALENESS | `last_activity_at` (OPEN deals) | -- | DQ007, DQ013 |
| SOURCE_PERFORMANCE | `source` | -- | DQ005 |
| OWNER_PERFORMANCE | `owner` | -- | DQ006 |
| FORECASTING | `amount`, `status`, `stage`, `expected_close_date` | `probability`, `stage_entered_at`, `closed_at` (closed deals) | DQ002, DQ009, DQ010, DQ011, DQ012, DQ001, DQ016 |

This table is what makes readiness **analysis-specific, not global**:
missing `source` is not in `PIPELINE_VALUE`'s field list at all, so it
cannot block pipeline value, but it is `SOURCE_PERFORMANCE`'s only
required field. `FORECASTING` deliberately requires more (three
additional important fields, mostly P1/P2) than `PIPELINE_VALUE` (two P0
fields) -- forecasting extrapolates from timing/probability, so it
demands stronger readiness, per the BUILD 4 spec.

Each `AnalysisReadiness` result reports `status`, `required_fields`,
`available_fields`, `missing_fields`, `relevant_quality_blockers` (rule
IDs), a human-readable `reason`, and `coverage_ratio`.

### GOOD / LIMITED / INSUFFICIENT

- **GOOD**: every required field is well populated (>= 90%) and no
  relevant finding at `WARNING` or above is present.
- **LIMITED**: usable, but thinner than ideal -- a required field is
  50-90% populated, an important field is below 90%, or a relevant
  finding at `WARNING`/`ERROR` is present.
- **INSUFFICIENT**: do not attempt this analysis -- a required field has
  no source column at all, is populated below 50%, has zero eligible
  records in its scope (e.g. `SALES_CYCLE` with no closed deals), or a
  relevant finding is `CRITICAL`.

### `coverage_ratio` is not statistical confidence

`coverage_ratio` is the deterministic mean of the population rates
computed for that analysis's required+important fields. It is a
transparent, recomputable ratio -- not a confidence interval, not a
p-value, not derived from any sample-size or distributional reasoning.
Nothing in BUILD 4 computes statistical confidence; nothing claims to.

## Boundary: ingestion vs. data quality vs. business detection

| Stage | Owns | Example |
|---|---|---|
| BUILD 2/3 (CRDM + ingestion) | Shape/type validity. Blocks construction. | An invalid `status` string, a negative `activity_count`, an out-of-range `probability` -> row rejected. |
| **BUILD 4 (this build)** | Whether structurally-valid data is *trustworthy* -- and what can safely be computed from it. Never blocks anything, never repairs anything. | `expected_close_date < created_at`, a duplicated `deal_id`, a negative `amount`, missing `source`. |
| BUILD 5+ (future) | Business conclusions computed *from* trustworthy data. | Win rate, sales-cycle length, pipeline concentration, a "Proposal bottleneck," an owner underperforming. |

BUILD 1's synthetic "problematic" dataset plants twelve anomalies. BUILD
4 has rules for exactly the ones that are genuine data defects, and no
rule at all for the rest:

| Planted anomaly | BUILD 4 rule? |
|---|---|
| Duplicate records | Yes -- DQ001/DQ016 |
| Invalid dates (`expected_close_date < created_at`) | Yes -- DQ002 |
| Missing source data | Yes -- DQ005 |
| Proposal bottleneck | **No** -- business/detection (dwell-time trend) |
| Outbound conversion deterioration | **No** -- business/detection (win-rate trend by source) |
| Pipeline concentration | **No** -- business/detection (value concentration) |
| Stale deals | **No** -- business/detection (deal-level activity age; see [DQ015 scope](#dq015-scope)) |
| Sales-cycle deterioration | **No** -- business/detection (cycle-time trend) |
| Owner bottleneck | **No** -- business/detection (per-owner performance trend) |
| High-value outliers | **No** -- business/detection (statistical outlier judgment) |
| Win-rate deterioration | **No** -- business/detection (win-rate trend) |

`test_problematic_business_anomalies_are_not_reported_as_dq_findings`
(`tests/test_data_quality.py`) asserts none of BUILD 4's findings on this
dataset ever mention bottleneck/concentration/win-rate/cycle-deterioration
vocabulary, and that every finding's `rule_id` is one of the sixteen
registered DQ rules.

## Worked example

```python
from revops_core.ingestion import CSVIngestor
from revops_core.validation import validate_ingestion_result

result = CSVIngestor().ingest("examples/datasets/demo-b2b-problematic.csv")
report = validate_ingestion_result(result)

report.overall_score            # 99.9 -- close to perfect: a few real, low-prevalence defects
report.dimension_scores         # {UNIQUENESS: 99.94, CONSISTENCY: 99.96, COMPLETENESS: 100.0, ...}

[(f.rule_id, f.severity.value, f.affected_count) for f in report.findings]
# [('DQ005', 'INFO', 9), ('DQ002', 'WARNING', 4), ('DQ001', 'WARNING', 6), ('DQ016', 'INFO', 3), ('DQ015', 'INFO', 0)]

report.readiness_for(AnalysisFamily.PIPELINE_VALUE).status   # LIMITED -- duplicate deal_ids double-count value
report.readiness_for(AnalysisFamily.SOURCE_PERFORMANCE).status  # GOOD -- 9/303 missing source is not material
```

See [Quality Gate results](#quality-gate-results-2026-08-27) below for
the exact figures across all three official datasets.

## Adding a rule

1. Write `evaluate_dqNNN(ctx: RuleContext) -> list[DataQualityFinding]`
   in the module for its dimension (`validation/rules/<dimension>.py`).
2. Add one `QualityRule(rule_id="DQNNN", dimension=..., purpose=..., evaluate=evaluate_dqNNN)`
   to that module's `RULES` tuple.
3. Nothing else changes. `validation/rules/__init__.py` concatenates
   every module's `RULES` into `ALL_RULES`; `engine.py` iterates
   `ALL_RULES` and knows nothing about any individual rule, so the
   engine itself is never touched.

This is intentionally a plain list of functions, not a plugin framework
with dynamic discovery/registration hooks -- sixteen rules today does not
justify that machinery, and a flat, greppable registry is easier for a
future contributor to audit than an indirection layer would be.

## Limitations (by design, not oversight)

- **DQ004/DQ010's field attribution is message-based, not structured.**
  `RowIssue` (BUILD 3) does not carry a structured field name for a
  whole-`Deal` CRDM `ValidationError` (only for a single-field
  normalization failure) -- see `ingestion/csv_ingestor.py`. DQ004/DQ010
  detect a P0/`probability` mention via a `\bfield_name\b` regex against
  the validation error message instead. This is reliable in practice
  (Pydantic error messages name the offending field on its own line) but
  is a heuristic, not a structural guarantee; a future BUILD 3
  enhancement to attach a structured field name to every rejecting
  `RowIssue` would let this become exact.
- **No wall-clock fallback for `reference_date`.** When
  `DatasetMetadata.reference_date` is absent, BUILD 4 infers one as the
  latest `created_at`/`stage_entered_at`/`closed_at`/`last_activity_at`
  value anywhere in the dataset (never `expected_close_date`, which is
  forward-looking by design -- see `engine.resolve_reference_date`).
  `reference_date_inferred=True` on the report always says so. BUILD 3's
  `CSVIngestor` does not currently populate `reference_date` at all, so
  every demo dataset run through it today uses the inferred value.
- **DQ015 is silent (not wrong) without freshness metadata.** BUILD 3
  does not currently populate `loaded_at`/`generated_at` either, so
  DQ015 reports (as `INFO`) that dataset freshness could not be judged,
  for all three official datasets today.
- **Findings are per-rule, not per-instance.** Every rule currently
  produces at most one aggregate finding per run (e.g. one DQ001 finding
  listing every duplicated id, not one finding per duplicate pair). This
  keeps reports small and readable; `DataQualityFinding.id` is kept
  distinct from `rule_id` specifically so a future rule that needs
  multiple findings (e.g. one per affected segment) can do so without a
  schema change.
- **No cross-dataset or historical comparison.** Every score and finding
  is computed from a single `RevenueDataset` in isolation. Trend-style
  judgments ("is this worse than last month's export") are out of scope
  -- BUILD 4 evaluates one dataset's internal trustworthiness, not
  change over time.
- **CSV-sourced datasets only, transitively.** BUILD 4 consumes whatever
  BUILD 3 produces; no CRM-specific data-quality behavior exists because
  no CRM-specific ingestion exists yet.

## Quality gate results (2026-08-27)

Produced by running `CSVIngestor().ingest(...)` (BUILD 3) followed by
`validate_ingestion_result(...)` (BUILD 4) against all three official
datasets in `examples/datasets/`. Regenerate with the snippet in
[Worked example](#worked-example) against any dataset to reproduce these
numbers exactly -- the engine is fully deterministic.

| Dataset | Records | Overall score | Completeness | Validity | Consistency | Uniqueness | Timeliness |
|---|---|---|---|---|---|---|---|
| demo-b2b-healthy.csv | 300 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| demo-b2b-problematic.csv | 303 | 99.9 | 100.0 | 100.0 | 99.96 | 99.94 | 100.0 |
| demo-b2b-poor-data.csv | 90 | 91.64 | 91.64 | 100.0 | 100.0 | 100.0 | 100.0 |

Findings:

- **healthy**: DQ016 (INFO, uniqueness rate 100%), DQ015 (INFO, no
  freshness metadata). No WARNING/ERROR/CRITICAL findings at all.
- **problematic**: DQ005 (INFO, 9/303 = 2.97% missing source), DQ002
  (WARNING, 4/303 = 1.32% invalid close dates -- exactly the 4 planted),
  DQ001 (WARNING, 3 duplicated ids / 6 records = 1.98% -- exactly the 3
  planted), DQ016 (INFO, uniqueness 99.01%), DQ015 (INFO).
- **poor-data**: DQ005 (ERROR, 36/90 = 40.0% missing source), DQ007
  (ERROR, 31/90 = 34.44% missing last_activity_at), DQ008 (ERROR, 27/90 =
  30.0% missing stage_entered_at), DQ016 (INFO, 100% unique), DQ015
  (INFO). All three ERROR findings are exactly COMPLETENESS-dimension --
  poor-data's only real problem is missingness, and only that dimension
  score drops (91.64), matching its design intent.

Readiness, non-GOOD only:

- healthy: none (all 8 families GOOD).
- problematic: PIPELINE_VALUE, WIN_RATE, SALES_CYCLE, FORECASTING all
  LIMITED (driven by the DQ001 duplicate-id WARNING, which is relevant to
  all four); SOURCE_PERFORMANCE, STAGE_AGING, ACTIVITY_STALENESS,
  OWNER_PERFORMANCE all GOOD -- confirming missing `source` alone does
  not degrade `PIPELINE_VALUE`.
- poor-data: STAGE_AGING, ACTIVITY_STALENESS, SOURCE_PERFORMANCE,
  FORECASTING all LIMITED (population rates 60-84%, all above the 50%
  INSUFFICIENT floor); PIPELINE_VALUE, WIN_RATE, SALES_CYCLE,
  OWNER_PERFORMANCE all GOOD.

This confirms the three qualitative expectations from the BUILD 4 spec:
healthy scores highest with every analysis GOOD; problematic exposes its
genuine data-quality defects (and only those -- none of its planted
*business* anomalies appear as findings, see
[Boundary](#boundary-ingestion-vs-data-quality-vs-business-detection));
poor-data scores materially lower, concentrated entirely in
COMPLETENESS, and produces LIMITED readiness on exactly the analyses
that depend on its deliberately-sparse fields.
