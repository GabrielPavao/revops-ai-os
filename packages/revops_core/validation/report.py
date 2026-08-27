"""`DataQualityReport`: the full, structured outcome of running the BUILD 4
engine against one `RevenueDataset`.

Mirrors the shape of BUILD 3's `IngestionResult` (`ingestion/result.py`) --
one rich, typed object a caller inspects, rather than several loose
return values a caller has to remember to keep in sync.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

from .coverage import FieldCoverageReport
from .finding import DataQualityFinding
from .readiness import AnalysisReadiness
from .severity import Severity
from .dimension import QualityDimension

DQ_SCHEMA_VERSION = "1.0"
"""Bump when `DataQualityFinding`, `DataQualityReport`, or the rule set's
externally-visible shape changes -- mirrors `models.CRDM_SCHEMA_VERSION`."""


@dataclass(frozen=True)
class DataQualityReport:
    schema_version: str
    dataset_id: Optional[str]
    record_count: int
    total_row_count: Optional[int]
    """Rows the source file had, including any rejected before reaching
    the CRDM. `None` when no `IngestionResult` was supplied (row-level
    rejection history is then unknown)."""
    reference_date: Optional[date]
    reference_date_inferred: bool
    findings: tuple[DataQualityFinding, ...]
    overall_score: float
    dimension_scores: dict[QualityDimension, float]
    field_coverage: FieldCoverageReport
    analysis_readiness: tuple[AnalysisReadiness, ...]

    def findings_by_severity(self, severity: Severity) -> tuple[DataQualityFinding, ...]:
        return tuple(f for f in self.findings if f.severity is severity)

    def findings_by_dimension(self, dimension: QualityDimension) -> tuple[DataQualityFinding, ...]:
        return tuple(f for f in self.findings if f.dimension is dimension)

    def readiness_for(self, analysis) -> AnalysisReadiness:
        return next(r for r in self.analysis_readiness if r.analysis == analysis)

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "dataset_id": self.dataset_id,
            "record_count": self.record_count,
            "total_row_count": self.total_row_count,
            "reference_date": self.reference_date.isoformat() if self.reference_date else None,
            "reference_date_inferred": self.reference_date_inferred,
            "overall_score": self.overall_score,
            "dimension_scores": {d.value: s for d, s in self.dimension_scores.items()},
            "findings": [f.to_dict() for f in self.findings],
            "analysis_readiness": [
                {
                    "analysis": r.analysis.value,
                    "status": r.status.value,
                    "required_fields": list(r.required_fields),
                    "available_fields": list(r.available_fields),
                    "missing_fields": list(r.missing_fields),
                    "relevant_quality_blockers": list(r.relevant_quality_blockers),
                    "reason": r.reason,
                    "coverage_ratio": r.coverage_ratio,
                }
                for r in self.analysis_readiness
            ],
        }
