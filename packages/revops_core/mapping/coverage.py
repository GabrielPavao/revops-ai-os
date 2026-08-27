"""P0/P1/P2 coverage reporting for a `ConfirmedMapping`.

Reports *what mapping the CRDM field hierarchy will support*, not any
future analysis logic -- see docs/data-model/README.md#field-hierarchy-p0-p1-p2
for what each tier is used for downstream.
"""

from __future__ import annotations

from dataclasses import dataclass

from revops_core.models import P0_FIELDS, P1_FIELDS, P2_FIELDS

from .confirmed import ConfirmedMapping


@dataclass(frozen=True)
class MappingCoverageReport:
    mapped_p0: tuple[str, ...]
    missing_p0: tuple[str, ...]
    mapped_p1: tuple[str, ...]
    missing_p1: tuple[str, ...]
    mapped_p2: tuple[str, ...]
    missing_p2: tuple[str, ...]

    @property
    def is_p0_complete(self) -> bool:
        return not self.missing_p0

    @property
    def unavailable_for_analysis(self) -> tuple[str, ...]:
        """P1/P2 fields with no mapping -- analyses that need them (most
        metrics/detectors for P1, segmentation/attribution for P2, see
        docs/data-model/README.md) won't have data to work with. Does not
        include `missing_p0`: that's a dataset-level ingestion failure,
        not a "some analyses are limited" warning."""
        return (*self.missing_p1, *self.missing_p2)


def build_coverage_report(mapping: ConfirmedMapping) -> MappingCoverageReport:
    mapped = mapping.mapped_fields()
    return MappingCoverageReport(
        mapped_p0=tuple(sorted(P0_FIELDS & mapped)),
        missing_p0=tuple(sorted(P0_FIELDS - mapped)),
        mapped_p1=tuple(sorted(P1_FIELDS & mapped)),
        missing_p1=tuple(sorted(P1_FIELDS - mapped)),
        mapped_p2=tuple(sorted(P2_FIELDS & mapped)),
        missing_p2=tuple(sorted(P2_FIELDS - mapped)),
    )
