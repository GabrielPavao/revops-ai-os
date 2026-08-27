# Canonical Revenue Data Model (CRDM)

BUILD 2 output. Implemented in `packages/revops_core/models/`.

## Purpose

RevOps AI OS must eventually read revenue data from many different
sources -- CSV exports, HubSpot, Salesforce, Pipedrive, RD Station, and
others not yet chosen. Each of those has its own field names, its own
status semantics, its own stage taxonomy, and its own conventions for
representing a missing value. If every downstream stage (metrics,
scoring, detection, agents) had to know about all of that, adding a new
source would mean touching every stage.

The CRDM is the fix: **one normalized, typed language for revenue data**,
independent of where it came from. A source-specific record is mapped and
normalized once, into a `Deal`; everything after that point reads only
`Deal` and `RevenueDataset` objects.

```
External data
    v
Mapping            <- source-specific (BUILD 3+)
    v
Normalization      <- source-specific (BUILD 3+)
    v
CRDM               <- this build. Vendor-neutral from here down.
    v
Metrics / Scoring / Detection / Agents
```

**This build does not implement any CRM integration.** No CSV ingestion,
no HubSpot/Salesforce/Pipedrive/RD Station connector exists yet. Those are
BUILD 3's job. BUILD 2 only defines the target shape they will map into.

## Why vendor-neutral normalization matters

Without a canonical model, a metrics engine that wants "total open
pipeline value" would need to know, for every source, which column holds
the amount, what the currency convention is, which status strings mean
"open," and how missing values are spelled. That logic would be
duplicated (and drift) across metrics, scoring, and detection. With the
CRDM, that source-specific knowledge lives in exactly one place -- the
mapping layer -- and every later stage is written once against `Deal`.

## The `Deal` model

`Deal` (`packages/revops_core/models/deal.py`) is the primary CRDM entity:
a single canonical revenue opportunity. It is a `pydantic.BaseModel` with
explicit types on every field -- no untyped dictionaries are used as a
data contract anywhere in the CRDM.

Supporting concepts (Account, Owner, Pipeline, Stage) are represented as
plain fields on `Deal` (`account_id`, `owner`, `pipeline`, `stage`, ...)
rather than as separate linked entities. The MVP's metrics, scoring, and
detection needs don't require navigable relationships between them yet;
introducing separate `Account`/`Owner` models now would be speculative
structure with nothing to consume it.

### Example canonical `Deal`

```python
from revops_core.models import Deal

deal = Deal(
    deal_id="NC-00001",
    stage="Qualification",
    amount="47500",
    currency="BRL",
    status="OPEN",
    created_at="2026-04-10",
    expected_close_date="2026-06-24",
    deal_name="Palmares Saude S.A. - Northstar Payments",
    owner="Ana",
    source="Organic",
    segment="SMB",
    probability=0.10,
    activity_count=2,
)
```

`Deal.model_dump(mode="json")` for the example above:

```json
{
  "deal_id": "NC-00001",
  "stage": "Qualification",
  "amount": "47500",
  "status": "OPEN",
  "created_at": "2026-04-10",
  "expected_close_date": "2026-06-24",
  "deal_name": "Palmares Saude S.A. - Northstar Payments",
  "owner": "Ana",
  "stage_entered_at": null,
  "last_activity_at": null,
  "source": "Organic",
  "segment": "SMB",
  "closed_at": null,
  "account_id": null,
  "account_name": null,
  "currency": "BRL",
  "channel": null,
  "campaign": null,
  "industry": null,
  "product": null,
  "pipeline": null,
  "probability": 0.1,
  "loss_reason": null,
  "activity_count": 2,
  "region": null
}
```

## Field hierarchy: P0 / P1 / P2

Real CRM exports are rarely complete. The CRDM supports **progressive
enhancement**: a `Deal` is fully constructible from a minimal field set,
and every field beyond that is optional. When a field is genuinely
absent from the source, the canonical value is `None` -- the model never
invents a default in its place.

| Tier | Meaning | Fields |
|---|---|---|
| **P0** | Minimum core. Without these, a record can't usefully be treated as a Deal (pipeline value, win rate, etc. are undefined). | `deal_id`, `stage`, `amount`, `status`, `created_at`, `expected_close_date` |
| **P1** | Strongly recommended. Most metrics/detectors want these; a Deal missing some is still meaningfully analyzable. | `deal_name`, `owner`, `stage_entered_at`, `last_activity_at`, `source`, `segment`, `closed_at` |
| **P2** | Optional enrichment. Useful for segmentation/attribution/richer detection, not required for core revenue metrics. | `account_id`, `account_name`, `currency`, `channel`, `campaign`, `industry`, `product`, `pipeline`, `probability`, `loss_reason`, `activity_count`, `region` |

`P0_FIELDS`, `P1_FIELDS`, `P2_FIELDS` are exported from
`revops_core.models` as `frozenset[str]`, so future code (and tests) can
check tier membership programmatically instead of duplicating the list.
A test (`test_field_tiers_partition_all_deal_fields_exactly`) asserts
these three sets exactly partition every field on `Deal`, so this table
can't silently drift from the model.

## Status semantics

`DealStatus` is a closed enum: `OPEN`, `WON`, or `LOST`. Every source
system's own stage/status vocabulary (e.g. "Closed Won", "Fechado
Ganho", a numeric stage ID) must be mapped to one of these three by the
BUILD 3 mapping layer -- the CRDM itself does not know about any
source's stage names. `stage`, by contrast, stays as free text: it's a
source-specific label (e.g. "Proposal", "Negotiation") that metrics can
group by, but the CRDM does not enumerate or validate it, because stage
taxonomies vary per company and per pipeline.

An invalid `status` value (anything other than `OPEN`/`WON`/`LOST`) is
rejected at construction time -- this is a structural error, not a
data-quality judgment call.

## Amount representation

`amount` is `decimal.Decimal`, never `float`.

Binary floating point cannot exactly represent most base-10 fractional
amounts (`0.1 + 0.2 != 0.3` in IEEE-754 double precision), and money
figures accumulate that imprecision across a pipeline of sums, averages,
and forecasts. `Decimal` is exact for base-10 values, which is what money
is denominated in. Pydantic accepts `Decimal`, `str`, or `int` input for
this field and coerces it; `Deal.model_dump(mode="json")` serializes it
as a **string** (e.g. `"47500.00"`), not a JSON number, specifically so
downstream consumers of the JSON form don't round-trip it through a
float and lose precision either.

`amount` has no structural non-negativity constraint. Deliberately: a
negative or zero amount in source data is a data-quality signal (BUILD
4's job to flag), not a shape violation that should make the record
unrepresentable.

## Currency representation

`currency` is a 3-letter, uppercase, ISO-4217-shaped code
(`CurrencyCode`, `revops_core.models.enums`), normalized (stripped,
upper-cased) on input. It is **not a closed enum**. `BRL`, `USD`, and
`EUR` -- the currencies BUILD 1's synthetic datasets and the MVP's
initial target market (Brazil) actually use -- are exposed as named
constants (`CURRENCY_BRL`, `CURRENCY_USD`, `CURRENCY_EUR`) for
convenience, but any other 3-letter code is structurally valid too, so
onboarding a new market never requires a CRDM code change.

`currency` is P2 (optional) on `Deal` itself. `RevenueDataset`'s metadata
carries an optional `default_currency` as a documented fallback for
datasets where every deal shares one currency and the source doesn't
repeat it per row -- a per-deal `currency`, when present, always takes
precedence. Nothing infers a currency silently; if neither is present,
currency is unknown.

## Probability representation

`probability`, when present, is a **0-1 fraction** (e.g. `0.6`, not
`60`). This is the one genuinely ambiguous field in the spec (some CRMs
use 0-100, others 0-1), so the CRDM commits to a single canonical scale
and documents it here rather than guessing per record. Any source using
a 0-100 percentage scale (BUILD 1's synthetic datasets included) must be
converted to a fraction during mapping (BUILD 3) -- see
`tests/support.py` for the minimal, test-only version of that
conversion. Values outside `[0, 1]` are rejected structurally; `100` is
rejected specifically because it's the clearest sign a 0-100 value was
passed to a 0-1 field by mistake.

## Date representation

Every date-shaped field (`created_at`, `stage_entered_at`,
`expected_close_date`, `closed_at`, `last_activity_at`) is
`datetime.date`, never a raw string. All of BUILD 1's synthetic data (and
every source under consideration for BUILD 3) records dates without a
time component, so `date` -- not `datetime` -- is the canonical type
throughout; `DatasetMetadata.generated_at`/`loaded_at` use `datetime`
because those genuinely are timestamps of a process running, not a
business-recorded date. Pydantic accepts ISO-8601 `"YYYY-MM-DD"` strings
(or `date` objects directly) as input and always returns a `date`
instance.

## Optionality and progressive enhancement

Every P1/P2 field is `Optional[...] = None`. A blank/whitespace-only
string in the input (the shape a missing CSV cell or an empty CRM field
typically takes) is normalized to `None` before validation, so "absent"
always means the same thing regardless of how the source spelled it --
never an empty string standing in for "no value," and never a guessed
default. This lets analyses that don't need a given field run on data
that never had it, while analyses that do need it can check for `None`
explicitly instead of being fooled by an empty string.

## Structural validation vs. data-quality validation

The CRDM enforces exactly two categories of rule, and only the first
category can block a `Deal` from being constructed:

1. **Structural validation** (enforced by `Deal`, blocks construction):
   type correctness, `DealStatus` enum membership, `activity_count >=
   0`, `probability` in `[0, 1]`, a non-empty `deal_id`/`stage`, a
   3-letter `currency` code shape. These are shape violations -- the
   record cannot be represented as a `Deal` at all.
2. **Business/data-quality validation** (out of scope for BUILD 2,
   intentionally not enforced here): things like `expected_close_date <
   created_at`, a suspiciously round `amount`, a `WON` deal with no
   `closed_at`, or a stale `last_activity_at`. These are judgments about
   whether the data makes sense, not about whether it can be
   represented. A later detection stage (BUILD 4+) is responsible for
   finding and reporting these.

This split exists because RevOps AI OS has to analyze **messy real-world
CRM data**. If the CRDM rejected every business-rule violation at
construction time, a dataset with a handful of bad rows would be
entirely unusable instead of mostly usable-with-flagged-problems. A
`Deal` with `expected_close_date` before `created_at` is fully
constructible today; `test_expected_close_date_before_created_at_is_structurally_valid`
in `tests/test_crdm_models.py` pins this down so a future change can't
accidentally tighten it.

## `RevenueDataset`

`RevenueDataset` (`packages/revops_core/models/dataset.py`) is the
canonical container future engines should consume, instead of a bare
`list[Deal]` or raw source rows: a typed collection of `Deal`s plus the
`DatasetMetadata` describing where they came from.

```python
dataset.record_count  # len(dataset.deals) -- always derived, never stale
```

`record_count` is a computed property, not a stored field, precisely so
it can never disagree with the actual deal list.

### Example canonical `RevenueDataset`

```python
from revops_core.models import Deal, DatasetMetadata, RevenueDataset

dataset = RevenueDataset(
    deals=[deal],  # Deal instances, e.g. the one above
    metadata=DatasetMetadata(
        dataset_id="demo-b2b-healthy",
        source_type="csv",
        reference_date="2026-06-30",
        default_currency="BRL",
        record_count=1,
    ),
)
```

## Metadata

`DatasetMetadata` (`packages/revops_core/models/metadata.py`) holds
provenance, not revenue data: `dataset_id`, `source_type`,
`generated_at`/`loaded_at`, `reference_date`, `default_currency`,
`record_count` (descriptive only -- see above), and `schema_version`.
Every field except `schema_version` is optional, so a `RevenueDataset`
stays constructible even from a source that can't supply full
provenance (e.g. a bare CSV with no export timestamp).

## Schema versioning

`CRDM_SCHEMA_VERSION = "1.0"` (`revops_core.models.metadata`).
`DatasetMetadata.schema_version` defaults to this value. Any future
change to a canonical model's shape or semantics that matters to a
consumer (a new field, a changed type, a changed scale like
`probability`) should bump this constant and be documented here, so a
consumer can tell which contract a given `RevenueDataset` was produced
under.

## Serialization

Both `Deal` and `RevenueDataset` support `model_dump(mode="json")` /
`model_dump_json()`, producing plain JSON-compatible structures --
`Decimal` as a string, `date`/`datetime` as ISO-8601 strings,
`DealStatus` as its string value, `None` for absent fields. No custom
encoder is required on the consumer side. `tests/test_crdm_models.py`
covers both the JSON-safety of the dump and full round-trip
(`Deal`/`RevenueDataset` -> dump -> `model_validate` -> equal to the
original).

## What's NOT in BUILD 2

- No CSV, HubSpot, Salesforce, Pipedrive, or RD Station ingestion.
  `tests/support.py` contains a **test-only** helper that converts
  BUILD 1's synthetic CSVs into `RevenueDataset` objects, solely to prove
  the CRDM can represent BUILD 1's data. It is intentionally minimal
  (BUILD 1's columns already match `Deal` field names) and is not a
  general mapping system.
- No metrics, scoring, or detection logic.
- No cross-field business-rule validation on `Deal` (see "Structural
  validation vs. data-quality validation" above).

Both belong to later builds (BUILD 3 for ingestion/mapping, BUILD 4+ for
detection).
