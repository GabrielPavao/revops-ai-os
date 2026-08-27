"""Canonical enumerations and controlled value types shared by CRDM models."""

from __future__ import annotations

from enum import Enum
from typing import Annotated, Any

from pydantic import BeforeValidator, StringConstraints


class DealStatus(str, Enum):
    """Lifecycle status of a canonical Deal.

    A closed set by design: every Deal is unambiguously OPEN, WON, or LOST,
    regardless of how many pipeline stages or CRM-specific labels the
    originating source system uses for "won"/"lost". Any other value is a
    structural error -- see docs/data-model/README.md for the structural
    vs. business-quality validation split.
    """

    OPEN = "OPEN"
    WON = "WON"
    LOST = "LOST"


def _normalize_currency_code(value: Any) -> Any:
    """Uppercase and strip before pattern-checking (order matters: pydantic's
    StringConstraints checks `pattern` against the raw input, not after its
    own `to_upper`/`strip_whitespace` transforms, so normalization has to
    happen in an explicit BeforeValidator instead)."""
    return value.strip().upper() if isinstance(value, str) else value


CurrencyCode = Annotated[
    str,
    BeforeValidator(_normalize_currency_code),
    StringConstraints(pattern=r"^[A-Z]{3}$"),
]
"""An ISO 4217 currency code (e.g. "BRL", "USD", "EUR").

Deliberately NOT a closed Enum. Onboarding a new market or CRM must never
require a CRDM code change just to represent its currency, so any 3-letter
uppercase ISO 4217-shaped code is structurally valid. `CURRENCY_BRL`,
`CURRENCY_USD`, and `CURRENCY_EUR` below are provided as named constants for
convenience because they are the currencies BUILD 1's synthetic datasets and
the MVP's initial target market (Brazil) actually use -- not because other
currencies are unsupported.
"""

CURRENCY_BRL = "BRL"
CURRENCY_USD = "USD"
CURRENCY_EUR = "EUR"
