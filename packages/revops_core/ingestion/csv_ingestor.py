"""`CSVIngestor`: orchestrates the BUILD 3 flow end to end.

    Raw CSV -> CSVInspector -> MappingSuggester -> (confirmed mapping)
    -> FieldNormalizer -> Deal -> IngestionResult

This module wires the pieces together; it does not implement inspection,
matching, or normalization itself -- those stay in `ingestion.csv_inspector`,
`revops_core.mapping`, and `revops_core.normalization` respectively, so
none of this becomes one giant CSV importer file.
"""

from __future__ import annotations

from pathlib import Path
from typing import Mapping, Optional, Sequence

from pydantic import ValidationError

from revops_core.mapping import (
    ConfirmedMapping,
    MappingSuggester,
    MappingSuggestionResult,
    build_coverage_report,
    confirm_mapping,
)
from revops_core.models import P0_FIELDS, DatasetMetadata, Deal, RevenueDataset
from revops_core.normalization import (
    FieldNormalizer,
    NormalizationConfig,
    NormalizationError,
    detect_probability_scale,
)

from .csv_inspector import CSVInspection, CSVInspector, read_csv_rows
from .result import IngestionResult, SourceMetadata
from .row_issue import RowIssue


class CSVIngestor:
    def __init__(self, *, sample_size: int = 10):
        self._inspector = CSVInspector(sample_size=sample_size)
        self._suggester = MappingSuggester()

    def inspect(self, path: str | Path) -> CSVInspection:
        return self._inspector.inspect(path)

    def suggest_mapping(self, headers: Sequence[str]) -> MappingSuggestionResult:
        return self._suggester.suggest(headers)

    def ingest(
        self,
        path: str | Path,
        *,
        confirmed_mapping: Optional[ConfirmedMapping] = None,
        mapping_overrides: Optional[Mapping[str, Optional[str]]] = None,
        normalization_config: Optional[NormalizationConfig] = None,
        dataset_id: Optional[str] = None,
        source_type: str = "csv",
    ) -> IngestionResult:
        """Ingest one CSV file into a `RevenueDataset`.

        If `confirmed_mapping` is omitted, one is derived automatically
        from `suggest_mapping` (optionally adjusted by `mapping_overrides`)
        -- this is what lets a canonical-header CSV ingest with zero manual
        mapping. Pass `confirmed_mapping` explicitly (typically built via
        `mapping.confirm_mapping` after a human reviewed the suggestions)
        to use an already-confirmed mapping instead; `mapping_overrides` is
        ignored in that case.
        """
        config = normalization_config or NormalizationConfig()
        path = Path(path)
        inspection = self.inspect(path)
        suggestion_result = self.suggest_mapping(inspection.headers)

        source = SourceMetadata(
            file_name=path.name,
            row_count=inspection.row_count,
            column_count=len(inspection.headers),
            headers=inspection.headers,
        )

        if inspection.duplicate_headers:
            return self._dataset_level_failure(
                f"source has duplicate column headers {list(inspection.duplicate_headers)}; "
                "each mapped column must be unambiguous",
                suggestion_result=suggestion_result,
                mapping=None,
                coverage=None,
                source=source,
            )

        if confirmed_mapping is None:
            confirmed_mapping = confirm_mapping(
                suggestion_result, overrides=mapping_overrides, available_columns=inspection.headers
            )
        else:
            unknown = set(confirmed_mapping.canonical_to_source.values()) - set(inspection.headers)
            if unknown:
                return self._dataset_level_failure(
                    f"confirmed mapping references unknown source column(s) {sorted(unknown)}",
                    suggestion_result=suggestion_result,
                    mapping=confirmed_mapping,
                    coverage=None,
                    source=source,
                )

        coverage = build_coverage_report(confirmed_mapping)
        if not coverage.is_p0_complete:
            return self._dataset_level_failure(
                f"missing required P0 mapping for: {list(coverage.missing_p0)}",
                suggestion_result=suggestion_result,
                mapping=confirmed_mapping,
                coverage=coverage,
                source=source,
            )

        _, rows = read_csv_rows(path)
        normalizer = self._build_normalizer(confirmed_mapping, rows, config)

        deals: list[Deal] = []
        issues: list[RowIssue] = []
        accepted = 0
        rejected = 0

        for row_number, row in enumerate(rows, start=1):
            kwargs: dict = {}
            row_issues: list[RowIssue] = []
            row_failed = False

            for field, column in confirmed_mapping.canonical_to_source.items():
                raw = row.get(column)
                try:
                    value = normalizer.normalize(field, raw)
                except NormalizationError as exc:
                    if field in P0_FIELDS:
                        row_issues.append(
                            RowIssue(row_number, "error", str(exc), field=field, raw_value=raw)
                        )
                        row_failed = True
                    else:
                        row_issues.append(
                            RowIssue(
                                row_number,
                                "warning",
                                f"{exc}; field left unmapped for this row",
                                field=field,
                                raw_value=raw,
                            )
                        )
                        kwargs[field] = None
                    continue
                kwargs[field] = value

            if row_failed:
                issues.extend(row_issues)
                rejected += 1
                continue

            try:
                deal = Deal(**kwargs)
            except ValidationError as exc:
                issues.append(RowIssue(row_number, "error", f"CRDM validation failed: {exc}"))
                rejected += 1
                continue

            deals.append(deal)
            issues.extend(row_issues)
            accepted += 1

        metadata = DatasetMetadata(
            dataset_id=dataset_id or path.stem,
            source_type=source_type,
            default_currency=config.default_currency,
            record_count=accepted,
        )
        dataset = RevenueDataset(deals=deals, metadata=metadata)

        return IngestionResult(
            dataset=dataset,
            accepted_row_count=accepted,
            rejected_row_count=rejected,
            total_row_count=len(rows),
            row_issues=tuple(issues),
            mapping=confirmed_mapping,
            mapping_suggestions=suggestion_result,
            coverage=coverage,
            source=source,
            fields_unavailable_for_analysis=coverage.unavailable_for_analysis,
            dataset_level_error=None,
        )

    @staticmethod
    def _build_normalizer(
        confirmed_mapping: ConfirmedMapping, rows: list[dict], config: NormalizationConfig
    ) -> FieldNormalizer:
        probability_scale = config.probability_scale
        probability_column = confirmed_mapping.source_for("probability")
        if probability_column is not None and probability_scale == "auto":
            probability_scale = detect_probability_scale(row.get(probability_column) for row in rows)
        elif probability_column is None:
            probability_scale = "fraction"
        return FieldNormalizer(config, probability_scale)

    @staticmethod
    def _dataset_level_failure(
        message: str,
        *,
        suggestion_result: MappingSuggestionResult,
        mapping: Optional[ConfirmedMapping],
        coverage,
        source: SourceMetadata,
    ) -> IngestionResult:
        return IngestionResult(
            dataset=None,
            accepted_row_count=0,
            rejected_row_count=0,
            total_row_count=source.row_count,
            row_issues=(),
            mapping=mapping,
            mapping_suggestions=suggestion_result,
            coverage=coverage,
            source=source,
            fields_unavailable_for_analysis=coverage.unavailable_for_analysis if coverage else (),
            dataset_level_error=message,
        )
