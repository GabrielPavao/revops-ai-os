"""File inspection: read a CSV and describe its shape before any mapping
decision is made.

`read_csv_rows` is shared by `CSVInspector` and `CSVIngestor` so the file
is parsed the same way (same dialect, same encoding) in both places.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

InferredType = Literal["empty", "numeric", "date", "text"]

_DEFAULT_SAMPLE_SIZE = 10


def read_csv_rows(path: str | Path) -> tuple[tuple[str, ...], list[dict[str, str]]]:
    """Parse a CSV file with `csv.DictReader`, UTF-8, no locale guessing."""
    with Path(path).open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        headers = tuple(reader.fieldnames or ())
        rows = [dict(row) for row in reader]
    return headers, rows


def _raw_headers(path: str | Path) -> list[str]:
    with Path(path).open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        return next(reader, [])


def _looks_numeric(value: str) -> bool:
    text = value.strip()
    if not text:
        return False
    try:
        float(text)
    except ValueError:
        return False
    return True


def _looks_date(value: str) -> bool:
    text = value.strip()
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return False
    return text[:4].isdigit() and text[5:7].isdigit() and text[8:10].isdigit()


def _infer_type(values: list[str]) -> InferredType:
    if not values:
        return "empty"
    if all(_looks_date(v) for v in values):
        return "date"
    if all(_looks_numeric(v) for v in values):
        return "numeric"
    return "text"


@dataclass(frozen=True)
class ColumnProfile:
    """What file inspection can tell about one source column, before any
    mapping decision is made."""

    name: str
    position: int
    non_empty_count: int
    empty_count: int
    sample_values: tuple[str, ...]
    inferred_type: InferredType


@dataclass(frozen=True)
class CSVInspection:
    headers: tuple[str, ...]
    row_count: int
    columns: tuple[ColumnProfile, ...]
    duplicate_headers: tuple[str, ...]
    """Header names that appear more than once in the raw file. `csv.DictReader`
    silently keeps only the last occurrence's value per row for a repeated
    key, so a duplicate header is a real correctness hazard, not just a
    cosmetic one -- `CSVIngestor` refuses to ingest a file that has one."""


class CSVInspector:
    """Inspects headers, sample values, and a basic inferred type per
    column. Makes no mapping decision -- see `mapping.MappingSuggester`."""

    def __init__(self, sample_size: int = _DEFAULT_SAMPLE_SIZE):
        self._sample_size = sample_size

    def inspect(self, path: str | Path) -> CSVInspection:
        headers, rows = read_csv_rows(path)
        raw_headers = _raw_headers(path)
        duplicates = tuple(
            sorted({h for h in raw_headers if raw_headers.count(h) > 1})
        )

        columns = []
        for position, name in enumerate(headers):
            values = [row.get(name, "") or "" for row in rows]
            non_empty = [v for v in values if v.strip()]
            columns.append(
                ColumnProfile(
                    name=name,
                    position=position,
                    non_empty_count=len(non_empty),
                    empty_count=len(values) - len(non_empty),
                    sample_values=tuple(non_empty[: self._sample_size]),
                    inferred_type=_infer_type(non_empty),
                )
            )

        return CSVInspection(
            headers=headers,
            row_count=len(rows),
            columns=tuple(columns),
            duplicate_headers=duplicates,
        )
