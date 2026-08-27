"""Errors raised by the BUILD 3 normalization layer."""

from __future__ import annotations


class NormalizationError(ValueError):
    """A raw source value cannot be safely, deterministically normalized.

    Raised only for values that are genuinely unparseable or ambiguous
    given the active `NormalizationConfig` -- never used to signal a
    business-quality judgment (that split is enforced by the CRDM itself,
    see docs/data-model/README.md#structural-validation-vs-data-quality-validation).
    """
