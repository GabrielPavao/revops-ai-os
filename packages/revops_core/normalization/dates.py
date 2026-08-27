"""Deterministic date normalization.

ISO-8601 (`YYYY-MM-DD`) is always accepted -- it is unambiguous. Any other
format is rejected unless the caller has configured it explicitly via
`NormalizationConfig.date_input_formats`; a bare ambiguous string like
`01/02/2026` (DD/MM vs MM/DD) is never guessed.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from .config import NormalizationConfig
from .errors import NormalizationError

_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def normalize_date(raw: str, config: NormalizationConfig) -> date:
    """Parse a non-blank date string using ISO-8601 first, then any
    explicitly configured `date_input_formats`, in order."""
    text = raw.strip()
    if _ISO_RE.match(text):
        try:
            return date.fromisoformat(text)
        except ValueError as exc:
            raise NormalizationError(f"{text!r} looks like ISO-8601 but is not a valid date") from exc
    for fmt in config.date_input_formats:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise NormalizationError(
        f"date value {text!r} is not ISO-8601 (YYYY-MM-DD) and matches none of the "
        f"configured date_input_formats {config.date_input_formats!r}; an ambiguous "
        "format is never guessed -- configure the source's actual convention"
    )
