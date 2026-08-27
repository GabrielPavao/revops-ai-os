"""Canonical Revenue Data Model (CRDM) -- public API.

Vendor-neutral canonical models for revenue data. Any source system (CSV,
HubSpot, Salesforce, Pipedrive, RD Station, ...) is mapped and normalized
(BUILD 3) into these models before metrics, scoring, detection, or agents
ever touch it. See docs/data-model/README.md.
"""

from __future__ import annotations

from .dataset import RevenueDataset
from .deal import P0_FIELDS, P1_FIELDS, P2_FIELDS, Deal
from .enums import CURRENCY_BRL, CURRENCY_EUR, CURRENCY_USD, CurrencyCode, DealStatus
from .metadata import CRDM_SCHEMA_VERSION, DatasetMetadata

__all__ = [
    "Deal",
    "DealStatus",
    "CurrencyCode",
    "CURRENCY_BRL",
    "CURRENCY_USD",
    "CURRENCY_EUR",
    "P0_FIELDS",
    "P1_FIELDS",
    "P2_FIELDS",
    "RevenueDataset",
    "DatasetMetadata",
    "CRDM_SCHEMA_VERSION",
]
