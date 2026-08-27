# CSV Ingestion & Smart Mapping (BUILD 3)

Implemented in `packages/revops_core/ingestion/`, `packages/revops_core/mapping/`,
and `packages/revops_core/normalization/`.

## Purpose

BUILD 2 defined the CRDM -- the vendor-neutral shape (`Deal`, `RevenueDataset`)
every revenue source eventually maps into. BUILD 3 builds the first real
producer of that shape: a CSV ingestion pipeline that takes an arbitrary
B2B revenue CSV export (not just BUILD 1's own synthetic files) and turns
it into a `RevenueDataset`, honestly reporting what worked, what didn't,
and why.

```
Raw CSV
  v
File Inspection      (ingestion.CSVInspector)
  v
Column Detection     (ingestion.ColumnProfile)
  v
Smart Mapping         (mapping.MappingSuggester)  -- deterministic, no LLM
  v
Mapping Confirmation  (mapping.confirm_mapping)    -- programmatic contract
  v
Normalization         (normalization.FieldNormalizer)
  v
CRDM                  (models.Deal / models.RevenueDataset)
  v
Ingestion Result       (ingestion.IngestionResult)
```

## File inspection & column detection

`CSVInspector.inspect(path)` reads the file once and returns a
`CSVInspection`: the header list, total row count, and one `ColumnProfile`
per column (`name`, `position`, non-empty/empty counts, up to 10 sample
values, and a basic inferred type -- `"empty"`, `"numeric"`, `"date"`, or
`"text"`, from the column's actual values). It also flags
`duplicate_headers`: `csv.DictReader` silently keeps only the last
occurrence's value for a repeated header name, so `CSVIngestor` refuses to
ingest a file with duplicate headers rather than silently mis-attributing
a column's data.

This step makes no mapping decision -- it only describes the file.

## Smart mapping

`MappingSuggester.suggest(headers)` (`mapping/suggester.py`) proposes a
canonical field for each header, deterministically:

1. **Exact match**: the header is character-for-character a `Deal` field
   name (e.g. `"amount"` -> `amount`).
2. **Normalized-name match**: the header, folded to snake_case with
   accents stripped (`normalization.normalize_token` -- `"Última
   Atividade"` -> `ultima_atividade`), equals the field name.
3. **Alias match**: the normalized header matches one of a hand-curated
   table of known synonyms per field (`mapping/aliases.py`), English and
   Portuguese (`"Deal Value"` / `"valor"` -> `amount`, `"responsavel"` ->
   `owner`, `"data_fechamento_prevista"` -> `expected_close_date`, ...).
4. **Conservative fuzzy match**: only if nothing above matched, a
   `difflib.SequenceMatcher` ratio against the field name and its aliases
   -- >= 0.84 is `MEDIUM`, >= 0.68 is `LOW`, otherwise the field is simply
   not a candidate for that header.

No LLM and no statistical model are involved anywhere in this pipeline --
every suggestion traces back to one of the four deterministic rules above.

### Mapping confidence

`MappingConfidence` is `EXACT > HIGH > MEDIUM > LOW > UNMAPPED`, in that
order. It is **a heuristic tier describing which rule fired, not a
calibrated statistical probability** -- `HIGH` does not mean "90% likely
correct," it means "an exact name or documented alias matched." See
`mapping/confidence.py`.

### Ambiguity

Suggestions resolve **tier by tier**, strongest first: every `EXACT`
match is settled before any `HIGH` match is even considered, and so on
down to `LOW`. This means a confident match can never be silently
invalidated by an unrelated field's weak fuzzy collision on the same
column -- a stronger claim always wins the column outright before a
weaker one gets a chance to compete for it.

A genuine tie **within** a tier is never resolved silently; it is
surfaced as ambiguity instead, in both directions the spec calls out:

- **Several columns, one field** ("`Amount`" and "`Deal Value`" both
  alias-match `amount` at `HIGH`): the field's suggestion has
  `source_column=None`, `confidence=UNMAPPED`, and
  `alternative_columns=("Amount", "Deal Value")`.
- **One column, several fields** (a header like `"closing date"` fuzzy-matches
  both `expected_close_date` and `closed_at` at the same `LOW` tier,
  with neither an exact `expected_close_date` nor `closed_at` column
  present to settle it first): both fields come back ambiguous, and
  `MappingSuggestionResult.column_ambiguities["closing date"]` lists
  both canonical fields it could plausibly mean.

Neither case is auto-resolved. Both require a caller to pick a side via
`confirm_mapping`'s `overrides`.

### Universal template

A CSV whose headers are already the canonical `Deal`/`RevenueDataset`
field names (BUILD 1's own datasets, and any export using the official
22-column template documented in
`docs/data-model/demo-datasets.md#data-contract`) maps every column at
`EXACT` confidence, with zero ambiguity and zero manual mapping required.

### Example: a foreign CRM export

```python
from revops_core.mapping import MappingSuggester

headers = [
    "Opportunity ID", "Opportunity Name", "Deal Value", "Pipeline Stage",
    "Deal Status", "Sales Rep", "Create Date", "Expected Close",
    "Actual Close Date", "Last Contact Date", "Lead Source", "Customer Segment",
]
result = MappingSuggester().suggest(headers)
# result.by_field()["amount"].source_column == "Deal Value"   (HIGH, alias)
# result.by_field()["deal_id"].source_column == "Opportunity ID"  (HIGH, alias)
# result.by_field()["stage"].source_column == "Pipeline Stage"    (HIGH, alias)
```

None of these headers match a canonical `Deal` field name; every one of
them resolves through the documented alias table, still with zero
guessing involved.

## Mapping confirmation contract

`mapping.confirm_mapping(suggestion_result, overrides=None,
available_columns=None) -> ConfirmedMapping` is the programmatic hand-off
point between "system suggests" and "user confirms/changes" -- there is no
UI here (out of scope for BUILD 3); a future frontend would render
`MappingSuggestionResult`, collect a human's edits, and pass them as
`overrides`.

```python
from revops_core.mapping import confirm_mapping

# Accept every unambiguous suggestion as-is, but redirect `amount` to a
# specific column (resolving what would otherwise be ambiguous) and force
# `region` to stay unmapped even though something matched it:
confirmed = confirm_mapping(
    suggestion_result,
    overrides={"amount": "Deal Value", "region": None},
)
```

`CSVIngestor.ingest(path, confirmed_mapping=..., ...)` accepts an
already-built `ConfirmedMapping` directly, or -- if omitted -- derives one
automatically from `suggest_mapping` (optionally adjusted by
`mapping_overrides`). This is what lets a canonical-header CSV ingest with
no confirmation step at all, per the "system suggests -> user confirms ->
ingestion runs on the confirmed mapping" workflow.

## Normalization

`normalization.FieldNormalizer`, configured by a `NormalizationConfig`,
converts a raw mapped cell into the type `Deal` expects. Blank (`None` or
whitespace-only) always normalizes to `None`, matching the CRDM's own
"absence, never invention" rule.

| Field(s) | Rule |
|---|---|
| `status` | Table of safe OPEN/WON/LOST variants (`open`, `won`, `closed_won`, `closed won`, `ganho`, `perdido`, ...) in `normalization/status.py`. Anything else is rejected -- a source-specific stage label says nothing certain about OPEN/WON/LOST. |
| Date fields | ISO-8601 (`YYYY-MM-DD`) always accepted. Any other format requires an explicit `NormalizationConfig.date_input_formats` entry (e.g. `("%d/%m/%Y",)`); an ambiguous string like `01/02/2026` is otherwise rejected, never guessed. |
| `amount` | Plain numeric by default (`"47500"`, `"47500.50"`). A locale-formatted amount (thousands separators, `"R$ 125.000,00"`) is only accepted when `NormalizationConfig.decimal_convention` is explicitly set to `"us"` or `"br"` -- never inferred from the string itself. |
| `probability` | `NormalizationConfig.probability_scale="auto"` (default) inspects every non-blank value mapped to the column *once, for the whole dataset*: any value greater than 1 marks the entire column as a 0-100 percent scale (divided by 100); otherwise every value is treated as already a 0-1 fraction. This is a documented, deterministic, dataset-wide rule -- never a per-row guess about what a bare `"50"` means. `"fraction"`/`"percent"` force one behavior always. |
| `activity_count` | Parsed as a plain integer. A negative value parses fine here -- it is `Deal`'s own `activity_count >= 0` structural rule (not a normalization concern) that rejects it, so the row fails with the CRDM's own validation error rather than a duplicated check. |
| Plain text fields (`deal_name`, `owner`, `source`, `segment`, `account_id`, ...) and `currency` | Passed through unchanged; `Deal` already strips whitespace, treats blank as absent, and (for `currency`) validates/normalizes case and shape itself. |

`NormalizationConfig.default_currency`, when set and no `currency` column
is mapped, is recorded on `RevenueDataset.metadata.default_currency` --
never invented per-deal, matching the CRDM's own documented fallback
mechanism (docs/data-model/README.md#currency-representation).

## Ingestion result

`CSVIngestor.ingest(...)` returns an `IngestionResult`, never a bare list
of `Deal`s:

- `dataset`: the `RevenueDataset` of successfully normalized rows (or
  `None` only on a dataset-level failure).
- `accepted_row_count` / `rejected_row_count` / `total_row_count`.
- `row_issues`: every `RowIssue` (row number, field, severity, message,
  raw value) encountered -- both rows that failed and warnings on rows
  that still succeeded.
- `mapping` (the `ConfirmedMapping` actually used) and
  `mapping_suggestions` (the original `MappingSuggestionResult`, kept for
  transparency even after confirmation).
- `coverage`: the `MappingCoverageReport` (see below).
- `source`: file name, row/column counts, headers.
- `fields_unavailable_for_analysis`: P1/P2 fields with no mapping at all.
- `dataset_level_error`: set (with `dataset=None`) when ingestion could
  not proceed at all -- see below.

## Row failures vs. dataset-level failure

BUILD 3 never silently drops a row.

- **Row-level, optional field**: a mapped P1/P2 field's raw value fails to
  normalize (garbled, not just blank) -> that field is left `None` for
  this row, a `"warning"` `RowIssue` is recorded, and the row still
  proceeds -- consistent with the CRDM already treating P1/P2 absence as
  fully legitimate. This is *never guessing a value*; it's honestly
  recording "unavailable" instead of a fabricated normalization.
- **Row-level, required field**: a mapped P0 field's value is blank or
  fails to normalize, or the fully-assembled row still fails `Deal`'s own
  structural validation (e.g. a negative `activity_count`, an invalid
  `status`) -> an `"error"` `RowIssue` is recorded, the row is excluded
  from `dataset`, and every other row is still processed.
- **Dataset-level failure**: a required P0 canonical field has *no*
  confirmed mapping at all, the source has duplicate headers, or a
  confirmed mapping references a column that doesn't exist in the file.
  No rows are processed; `dataset=None`, `dataset_level_error` explains
  why. Ingestion never pretends to have succeeded when the mapping itself
  makes that impossible.

Negative business data that's structurally valid but questionable (an
`expected_close_date` before `created_at`, a duplicate `deal_id`) is
**not** cleaned up or rejected here -- the CRDM already decided those are
structurally representable (docs/data-model/README.md#structural-validation-vs-data-quality-validation),
and diagnosing them is BUILD 4's job, not ingestion's.

## Missing field coverage

`mapping.build_coverage_report(confirmed_mapping) -> MappingCoverageReport`
reports, per tier, which CRDM fields got a source column and which didn't
(`mapped_p0`/`missing_p0`, `mapped_p1`/`missing_p1`, `mapped_p2`/`missing_p2`).
`missing_p0` non-empty is a dataset-level failure (see above);
`unavailable_for_analysis` (missing P1 + missing P2) is descriptive only --
BUILD 3 reports it and does not decide what any future analysis can or
can't do with it.

## Limitations (by design, not oversight)

- **CSV only.** No HubSpot, Salesforce, Pipedrive, RD Station, or any
  other CRM API integration exists yet. Those are future builds; nothing
  here assumes a particular one is coming next.
- **No LLM-based mapping.** Every suggestion is exact/normalized/alias/fuzzy,
  fully deterministic and reproducible -- see "Smart mapping" above.
- **No frontend.** `confirm_mapping`'s `overrides` is the full
  human-in-the-loop contract; rendering suggestions and collecting a
  user's choices is a future build's job.
- **No data-quality scoring, pipeline metrics, or detection.** Ingestion
  reports what it could and couldn't structurally represent; it does not
  judge whether the resulting data is *healthy* (BUILD 4+).
