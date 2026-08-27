"""BUILD 4 public entry point.

    CSV -> CSVIngestor (BUILD 3) -> RevenueDataset (BUILD 2)
                                          v
                              validate_revenue_dataset (BUILD 4)
                                          v
                                  DataQualityReport
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from revops_core.ingestion import IngestionResult
from revops_core.models import Deal, RevenueDataset

from .coverage import build_field_coverage
from .readiness import assess_all
from .rule import RuleContext
from .rules import ALL_RULES
from .scoring import compute_score, dimension_scores
from .report import DQ_SCHEMA_VERSION, DataQualityReport

_REFERENCE_DATE_FIELDS = ("created_at", "stage_entered_at", "closed_at", "last_activity_at")
"""Deliberately excludes `expected_close_date`: it is a forward-looking
forecast (an OPEN deal's expected_close_date is routinely well after
"today" by design), so including it would skew the inferred reference
date into the future and make DQ013/DQ014 (future-date checks) unable to
ever fire against real data. Every field here is instead a backward- or
present-looking observation -- the latest one seen is a reasonable proxy
for "as of when was this dataset assembled"."""


def resolve_reference_date(dataset: RevenueDataset) -> tuple[Optional[date], bool]:
    """The dataset's "as of" date, used by the TIMELINESS rules and by
    every readiness assessment that needs to know what "recent" means.

    `DatasetMetadata.reference_date` wins whenever it's set -- that is
    the dataset's own, authoritative claim about when it was produced.
    When absent (BUILD 3's `CSVIngestor` does not currently populate it),
    this falls back to the latest date value observed anywhere across the
    dataset's own deals: a deterministic, reproducible choice that never
    depends on wall-clock "today" (which would make the report's result
    for the same file change depending on when it happens to run) and
    never invents a date that isn't already in the data. The returned
    `bool` says whether the fallback was used, so a caller/report can see
    this was inferred rather than authoritative.

    Returns `(None, False)` only for a dataset with no deals at all.
    """
    if dataset.metadata.reference_date is not None:
        return dataset.metadata.reference_date, False
    candidates: list[date] = []
    for deal in dataset.deals:
        for field_name in _REFERENCE_DATE_FIELDS:
            value = getattr(deal, field_name)
            if value is not None:
                candidates.append(value)
    if not candidates:
        return None, False
    return max(candidates), True


def validate_revenue_dataset(
    dataset: RevenueDataset, *, ingestion_result: Optional[IngestionResult] = None
) -> DataQualityReport:
    """Run every registered DQ rule against `dataset` and return a full
    `DataQualityReport`.

    `ingestion_result` is optional but recommended: without it, DQ004
    (missing P0 field) cannot be evaluated -- a P0-incomplete row never
    became a `Deal` in the first place, so it is invisible to `dataset`
    alone -- and `field_coverage.mapping_coverage` is `None` (schema
    availability is unknown, not assumed). Pass the `IngestionResult`
    BUILD 3's `CSVIngestor.ingest(...)` returned to get the complete
    picture; `validate_ingestion_result` below does this for you.
    """
    deals: tuple[Deal, ...] = tuple(dataset.deals)
    reference_date, inferred = resolve_reference_date(dataset)

    deals_by_id: dict[str, list[Deal]] = {}
    for deal in deals:
        deals_by_id.setdefault(deal.deal_id, []).append(deal)

    ctx = RuleContext(
        deals=deals,
        metadata=dataset.metadata,
        ingestion_result=ingestion_result,
        reference_date=reference_date,
        reference_date_inferred=inferred,
        deals_by_id=deals_by_id,
    )

    findings = tuple(finding for rule in ALL_RULES for finding in rule.evaluate(ctx))

    overall = compute_score(findings)
    dim_scores = dimension_scores(findings)

    mapping_coverage = ingestion_result.coverage if ingestion_result is not None else None
    field_coverage = build_field_coverage(deals, mapping_coverage)

    readiness = assess_all(deals, findings, field_coverage)

    return DataQualityReport(
        schema_version=DQ_SCHEMA_VERSION,
        dataset_id=dataset.metadata.dataset_id,
        record_count=len(deals),
        total_row_count=ingestion_result.total_row_count if ingestion_result is not None else None,
        reference_date=reference_date,
        reference_date_inferred=inferred,
        findings=findings,
        overall_score=overall.score,
        dimension_scores=dim_scores,
        field_coverage=field_coverage,
        analysis_readiness=readiness,
    )


def validate_ingestion_result(result: IngestionResult) -> DataQualityReport:
    """Convenience wrapper for the common case: run BUILD 4 directly on
    what BUILD 3's `CSVIngestor.ingest(...)` returned.

    Raises `ValueError` if ingestion failed at the dataset level (`result.dataset
    is None`) -- there is nothing to validate; BUILD 4 diagnoses a
    dataset's data quality, it doesn't repeat BUILD 3's own
    dataset-level-failure reporting (`result.dataset_level_error`).
    """
    if result.dataset is None:
        raise ValueError(
            "cannot run data quality validation: ingestion failed at the dataset level "
            f"({result.dataset_level_error!r}); there is no RevenueDataset to validate"
        )
    return validate_revenue_dataset(result.dataset, ingestion_result=result)
