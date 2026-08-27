"""RevenueDataset: the canonical container for a collection of Deals."""

from __future__ import annotations

from typing import List

from pydantic import BaseModel, ConfigDict, Field

from .deal import Deal
from .metadata import DatasetMetadata


class RevenueDataset(BaseModel):
    """A coherent, typed collection of canonical Deals plus provenance.

    Downstream engines (metrics, scoring, detection, agents) should accept
    a RevenueDataset, not a bare list of Deals and not raw source rows, so
    that provenance (source type, reference date, schema version) always
    travels with the data it describes.
    """

    model_config = ConfigDict(extra="forbid")

    deals: List[Deal] = Field(default_factory=list)
    metadata: DatasetMetadata = Field(default_factory=DatasetMetadata)

    @property
    def record_count(self) -> int:
        """Authoritative deal count, derived from `deals` rather than trusted from metadata."""
        return len(self.deals)
