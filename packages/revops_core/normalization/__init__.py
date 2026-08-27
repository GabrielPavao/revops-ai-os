"""BUILD 3 normalization: turns mapped-but-raw source strings into the
typed values the CRDM (`revops_core.models`) expects.

Deterministic only -- see `NormalizationConfig` for every place an
ambiguous source format (a non-ISO date, a locale-formatted amount, a
0-100 vs 0-1 probability scale) must be resolved explicitly rather than
guessed. See docs/ingestion/README.md#normalization.
"""

from __future__ import annotations

from .config import DecimalConvention, NormalizationConfig, ProbabilityScale
from .counts import normalize_int
from .dates import normalize_date
from .errors import NormalizationError
from .field_normalizer import DATE_FIELDS, FieldNormalizer
from .money import normalize_amount
from .probability import ResolvedScale, detect_probability_scale, normalize_probability
from .status import normalize_status
from .text import blank_to_none, normalize_token

__all__ = [
    "NormalizationConfig",
    "DecimalConvention",
    "ProbabilityScale",
    "ResolvedScale",
    "NormalizationError",
    "FieldNormalizer",
    "DATE_FIELDS",
    "normalize_status",
    "normalize_date",
    "normalize_amount",
    "normalize_probability",
    "detect_probability_scale",
    "normalize_int",
    "normalize_token",
    "blank_to_none",
]
