"""BUILD 4 -- Data Quality & Validation Engine.

Deterministic evaluation of whether an ingested `RevenueDataset` is
trustworthy enough for downstream RevOps analysis. Answers two questions:
what is wrong with the data (`DataQualityFinding`s), and what analyses can
safely be performed with what's available (`AnalysisReadiness`). See
docs/data-quality/README.md.

    from revops_core.ingestion import CSVIngestor
    from revops_core.validation import validate_ingestion_result

    result = CSVIngestor().ingest("deals.csv")
    report = validate_ingestion_result(result)
    report.overall_score            # 0-100
    report.dimension_scores         # {QualityDimension.COMPLETENESS: ..., ...}
    report.findings                 # tuple[DataQualityFinding, ...]
    report.analysis_readiness       # tuple[AnalysisReadiness, ...], one per AnalysisFamily
"""

from __future__ import annotations

from .coverage import FieldCoverageReport, FieldPopulation, build_field_coverage
from .dimension import QualityDimension
from .engine import resolve_reference_date, validate_ingestion_result, validate_revenue_dataset
from .finding import DataQualityFinding
from .readiness import AnalysisFamily, AnalysisReadiness, ReadinessStatus, assess_all, assess_family
from .report import DQ_SCHEMA_VERSION, DataQualityReport
from .rule import QualityRule, RuleContext
from .rules import ALL_RULES, RULES_BY_ID
from .scoring import ScoreBreakdown, compute_score, dimension_scores
from .severity import Severity

__all__ = [
    "validate_revenue_dataset",
    "validate_ingestion_result",
    "resolve_reference_date",
    "DataQualityReport",
    "DQ_SCHEMA_VERSION",
    "DataQualityFinding",
    "Severity",
    "QualityDimension",
    "QualityRule",
    "RuleContext",
    "ALL_RULES",
    "RULES_BY_ID",
    "compute_score",
    "dimension_scores",
    "ScoreBreakdown",
    "FieldCoverageReport",
    "FieldPopulation",
    "build_field_coverage",
    "AnalysisFamily",
    "AnalysisReadiness",
    "ReadinessStatus",
    "assess_all",
    "assess_family",
]
