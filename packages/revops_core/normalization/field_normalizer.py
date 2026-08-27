"""`FieldNormalizer`: dispatches a raw source cell to the right normalizer
for a given canonical CRDM field.

Blank handling lives here, once, for every field: `None`/whitespace-only
input always normalizes to `None` ("absent"), matching `Deal`'s own
blank-string-means-absent rule (docs/data-model/README.md#optionality-and-progressive-enhancement)
so a required (P0) field that comes back blank fails the same way a
missing field would.

Fields with no source-format ambiguity (plain text, `currency`) are passed
through as-is (beyond the shared blank check's own stripping): `Deal`
already validates/normalizes those itself, so duplicating that logic here
would just be two sources of truth for the same rule.
"""

from __future__ import annotations

from typing import Any

from .config import NormalizationConfig
from .counts import normalize_int
from .dates import normalize_date
from .money import normalize_amount
from .probability import ResolvedScale, normalize_probability
from .status import normalize_status
from .text import blank_to_none

DATE_FIELDS = frozenset(
    {"created_at", "stage_entered_at", "expected_close_date", "closed_at", "last_activity_at"}
)


class FieldNormalizer:
    """Bound to one dataset's `NormalizationConfig` and resolved probability
    scale, so callers don't have to thread those through every field."""

    def __init__(self, config: NormalizationConfig, probability_scale: ResolvedScale = "fraction"):
        self._config = config
        self._probability_scale = probability_scale

    def normalize(self, canonical_field: str, raw: Any) -> Any:
        """Return the normalized value, or `None` if `raw` is blank.

        Raises `normalization.errors.NormalizationError` if `raw` is
        non-blank but cannot be safely converted.
        """
        text = blank_to_none(raw)
        if text is None:
            return None
        if canonical_field == "status":
            return normalize_status(text, self._config.extra_status_aliases)
        if canonical_field in DATE_FIELDS:
            return normalize_date(text, self._config)
        if canonical_field == "amount":
            return normalize_amount(text, self._config)
        if canonical_field == "probability":
            return normalize_probability(text, self._probability_scale)
        if canonical_field == "activity_count":
            return normalize_int(text)
        return text
