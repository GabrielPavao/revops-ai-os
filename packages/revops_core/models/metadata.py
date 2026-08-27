"""Dataset-level metadata for a RevenueDataset."""

from __future__ import annotations

from datetime import date, datetime
from typing import Final, Optional

from pydantic import BaseModel, ConfigDict, Field

from .enums import CurrencyCode

CRDM_SCHEMA_VERSION: Final[str] = "1.0"
"""Current CRDM schema version. Bump this (and document the change under
docs/data-model/) whenever a canonical model's shape changes in a way that
matters to a consumer -- a new field, a changed type, a changed semantic
(e.g. probability scale). `DatasetMetadata.schema_version` records which
version a given RevenueDataset was produced under.
"""


class DatasetMetadata(BaseModel):
    """Provenance and shape information about a RevenueDataset.

    Distinct from the deals themselves: this describes *where the dataset
    came from and when*, not revenue data. Every field except
    `schema_version` is optional -- the CRDM must stay constructible even
    from a source that can't supply full provenance (e.g. a bare CSV with
    no export timestamp).
    """

    model_config = ConfigDict(extra="forbid")

    dataset_id: Optional[str] = None
    source_type: Optional[str] = None
    generated_at: Optional[datetime] = None
    loaded_at: Optional[datetime] = None
    reference_date: Optional[date] = None
    default_currency: Optional[CurrencyCode] = Field(
        default=None,
        description=(
            "Currency to assume for deals that omit their own `currency`. "
            "A per-deal `currency` always takes precedence; this is a "
            "documented fallback, never a silent per-deal invention."
        ),
    )
    record_count: Optional[int] = Field(
        default=None,
        ge=0,
        description="Descriptive only. The authoritative count is RevenueDataset.record_count.",
    )
    schema_version: str = CRDM_SCHEMA_VERSION
