"""Field coverage: two genuinely different questions, kept genuinely separate.

1. **Is the field mapped/available in the schema at all?** -- BUILD 3's
   question, already answered by `mapping.MappingCoverageReport`. Reused
   here verbatim, never re-derived, so there is exactly one source of
   truth for "did this source even have a column for this field."
2. **Of the records that made it into the dataset, what fraction actually
   have a non-null value for this field?** -- a new BUILD 4 question. A
   field can be fully mapped (a column existed) and still be mostly
   empty in practice (the CRM's users just didn't fill it in), or a field
   can be unmapped and therefore trivially 0% populated. Both facts are
   worth reporting, and neither implies the other.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from revops_core.mapping import MappingCoverageReport
from revops_core.models import P0_FIELDS, P1_FIELDS, P2_FIELDS, Deal

_ALL_FIELDS = tuple(sorted(P0_FIELDS)) + tuple(sorted(P1_FIELDS)) + tuple(sorted(P2_FIELDS))
_TIER_OF = {**{f: "P0" for f in P0_FIELDS}, **{f: "P1" for f in P1_FIELDS}, **{f: "P2" for f in P2_FIELDS}}


@dataclass(frozen=True)
class FieldPopulation:
    field: str
    tier: str
    mapped: Optional[bool]
    """Whether BUILD 3 found a source column for this field. `None` when
    no `MappingCoverageReport` was supplied (field mapping is unknown --
    see `build_field_coverage`), never guessed."""
    populated_count: int
    population_rate: Optional[float]
    """`populated_count / total_records * 100`, or `None` for an empty dataset."""


@dataclass(frozen=True)
class FieldCoverageReport:
    total_records: int
    fields: tuple[FieldPopulation, ...]
    mapping_coverage: Optional[MappingCoverageReport]
    """The BUILD 3 `MappingCoverageReport`, when available. `None` when
    the engine was run against a bare `RevenueDataset` with no
    `IngestionResult` -- schema-availability is then simply unknown,
    reported as such rather than assumed."""

    def by_field(self) -> dict[str, FieldPopulation]:
        return {f.field: f for f in self.fields}

    def tier_average_population_rate(self, tier: str) -> Optional[float]:
        rates = [f.population_rate for f in self.fields if f.tier == tier and f.population_rate is not None]
        if not rates:
            return None
        return round(sum(rates) / len(rates), 4)


def build_field_coverage(
    deals: "tuple[Deal, ...] | list[Deal]", mapping_coverage: Optional[MappingCoverageReport] = None
) -> FieldCoverageReport:
    total = len(deals)
    mapped_fields = None
    if mapping_coverage is not None:
        mapped_fields = set(mapping_coverage.mapped_p0) | set(mapping_coverage.mapped_p1) | set(mapping_coverage.mapped_p2)

    fields = []
    for field_name in _ALL_FIELDS:
        populated = sum(1 for d in deals if getattr(d, field_name) is not None)
        rate = round(100.0 * populated / total, 4) if total else None
        mapped = (field_name in mapped_fields) if mapped_fields is not None else None
        fields.append(
            FieldPopulation(
                field=field_name,
                tier=_TIER_OF[field_name],
                mapped=mapped,
                populated_count=populated,
                population_rate=rate,
            )
        )
    return FieldCoverageReport(total_records=total, fields=tuple(fields), mapping_coverage=mapping_coverage)
