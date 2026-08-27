"""The canonical Deal: RevOps AI OS's vendor-neutral revenue record.

Every source system (CSV export, HubSpot, Salesforce, Pipedrive, RD Station,
...) has its own shape for "a deal". A Deal here is what all of those get
mapped and normalized into, so that everything downstream of BUILD 2
(metrics, scoring, detection, agents) reads one language regardless of where
the data came from. See docs/data-model/README.md for the full rationale.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Final, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .enums import CurrencyCode, DealStatus

# ---------------------------------------------------------------------------
# Field hierarchy (progressive enhancement)
# ---------------------------------------------------------------------------
# The CRDM must stay constructible from incomplete, real-world CRM exports.
# Only P0 fields are required on every Deal; P1 and P2 fields may be absent,
# and absence is represented explicitly as `None` -- never guessed or
# defaulted to a stand-in value. See docs/data-model/README.md#field-hierarchy
# for what each tier is used for.
#
# P0 -- minimum core fields. Without these, a record cannot usefully be
#   treated as a Deal at all (metrics like pipeline value or win rate are
#   undefined without them).
# P1 -- strongly recommended. Most metrics and detectors want these, but a
#   Deal missing some of them is still meaningfully analyzable.
# P2 -- optional enrichment. Useful for segmentation, attribution, and
#   richer detection, but not required for core revenue metrics.

P0_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "deal_id",
        "stage",
        "amount",
        "status",
        "created_at",
        "expected_close_date",
    }
)

P1_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "deal_name",
        "owner",
        "stage_entered_at",
        "last_activity_at",
        "source",
        "segment",
        "closed_at",
    }
)

P2_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "account_id",
        "account_name",
        "currency",
        "channel",
        "campaign",
        "industry",
        "product",
        "pipeline",
        "probability",
        "loss_reason",
        "activity_count",
        "region",
    }
)


class Deal(BaseModel):
    """A single canonical revenue opportunity.

    Structural validation only: this model enforces *shape* (types, enum
    membership, non-negative counts, a 0-1 probability range) but
    deliberately does NOT enforce cross-field business rules such as
    `expected_close_date >= created_at`. Messy-but-structurally-valid CRM
    data must be representable as a Deal; catching business/data-quality
    problems in already-structurally-valid data is the job of a later
    detection stage (BUILD 4+), not the CRDM. See
    docs/data-model/README.md#validation-philosophy.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # --- P0: minimum core fields -------------------------------------------------
    deal_id: str = Field(min_length=1, description="Stable identifier. String, not assumed numeric.")
    stage: str = Field(min_length=1, description="Source-system stage/pipeline-step label, free text.")
    amount: Decimal = Field(description="Deal value. Decimal, never float -- see docs for rationale.")
    status: DealStatus
    created_at: date
    expected_close_date: date

    # --- P1: strongly recommended --------------------------------------------------
    deal_name: Optional[str] = None
    owner: Optional[str] = None
    stage_entered_at: Optional[date] = None
    last_activity_at: Optional[date] = None
    source: Optional[str] = None
    segment: Optional[str] = None
    closed_at: Optional[date] = None

    # --- P2: optional enrichment -----------------------------------------------
    account_id: Optional[str] = None
    account_name: Optional[str] = None
    currency: Optional[CurrencyCode] = None
    channel: Optional[str] = None
    campaign: Optional[str] = None
    industry: Optional[str] = None
    product: Optional[str] = None
    pipeline: Optional[str] = None
    probability: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Canonical scale is a 0-1 fraction, not 0-100. See docs for rationale.",
    )
    loss_reason: Optional[str] = None
    activity_count: Optional[int] = Field(default=None, ge=0)
    region: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def _blank_string_means_absent(cls, data: Any) -> Any:
        """Treat a blank/whitespace-only string as "not provided" (None).

        CSV and many CRM exports represent a missing value as an empty
        cell, which arrives here as `""`. An empty string is not itself a
        value, so normalizing it to `None` keeps "absent" explicit and
        consistent regardless of source, without inventing any data.
        """
        if isinstance(data, dict):
            return {
                key: (None if isinstance(value, str) and value.strip() == "" else value)
                for key, value in data.items()
            }
        return data
