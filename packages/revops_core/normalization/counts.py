"""Deterministic whole-number normalization (used for `activity_count`)."""

from __future__ import annotations

import re

from .errors import NormalizationError

_INT_RE = re.compile(r"^-?\d+$")


def normalize_int(raw: str) -> int:
    """Parse a non-blank whole-number string.

    Deliberately does not reject negative values itself -- a negative
    `activity_count` parses fine as an integer and is a *structural* CRDM
    rule (`Deal.activity_count >= 0`), not a normalization concern. Letting
    it flow through to `Deal` keeps that single rule in one place instead
    of duplicating it here; see docs/data-model/README.md#structural-validation-vs-data-quality-validation.
    """
    text = raw.strip()
    if not _INT_RE.match(text):
        raise NormalizationError(f"{text!r} is not a whole number")
    return int(text)
