"""Test-only helper: turn a BUILD 1 CSV row into a CRDM `Deal`.

This is NOT the BUILD 3 CSV ingestion/mapping system. It exists solely so
BUILD 2's test suite can prove that BUILD 1's synthetic datasets are
representable as CRDM objects, without building a general-purpose
ingestion pipeline. It hardcodes exactly two BUILD-1-specific facts a real
mapping layer would instead discover/configure per source:

- BUILD 1's CSV columns are already named identically to `Deal` fields, so
  no column-name mapping is needed here.
- BUILD 1's `probability` column is on a 0-100 scale; the CRDM's canonical
  `probability` is a 0-1 fraction (see docs/data-model/README.md), so this
  helper divides by 100.

Everything else -- blank cells becoming `None`, string-to-Decimal/date/int
coercion -- is handled by the `Deal` model itself.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from revops_core.models import Deal, DatasetMetadata, RevenueDataset


def deal_from_csv_row(row: dict[str, Any]) -> Deal:
    data = dict(row)
    probability = data.get("probability")
    if probability not in (None, ""):
        data["probability"] = float(probability) / 100
    return Deal(**data)


def dataset_from_csv(path: Path, *, source_type: str = "csv") -> RevenueDataset:
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    deals = [deal_from_csv_row(row) for row in rows]
    metadata = DatasetMetadata(
        dataset_id=path.stem,
        source_type=source_type,
        default_currency="BRL",
        record_count=len(deals),
    )
    return RevenueDataset(deals=deals, metadata=metadata)
