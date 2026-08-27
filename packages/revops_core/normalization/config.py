"""`NormalizationConfig`: the explicit, documented settings that resolve
every genuinely ambiguous conversion in BUILD 3 (date format, decimal
convention, probability scale).

Defaults are deliberately conservative: an ambiguous value is rejected
(`NormalizationError`) rather than silently guessed, unless the caller
opts into a specific convention here. See docs/ingestion/README.md#normalization.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

DecimalConvention = Literal["plain", "us", "br"]
"""How a numeric amount string is parsed:

- "plain" (default): bare digits with at most one `.` decimal point, no
  thousands separators (e.g. "47500", "47500.50"). Anything else is
  rejected -- a string with a `,` or `.` used as a thousands separator is
  ambiguous without knowing the source's locale.
- "us": `,` is a thousands separator, `.` is the decimal point
  (e.g. "1,234.56").
- "br": `.` is a thousands separator, `,` is the decimal point
  (e.g. "1.234,56" -- e.g. "R$ 125.000,00" once the currency symbol is
  stripped).
"""

ProbabilityScale = Literal["auto", "fraction", "percent"]
"""How a `probability` column's raw values map to the CRDM's canonical
0-1 fraction:

- "auto" (default): inspect every non-blank value mapped to `probability`
  across the dataset first. If any value is greater than 1, the entire
  column is treated as a 0-100 percent scale (divided by 100); otherwise
  every value is treated as already being a 0-1 fraction. A value can
  never exceed 1 on the canonical scale, so seeing one is an unambiguous,
  deterministic signal of a percent-scale column -- this is a documented
  rule, not a per-row guess.
- "fraction": always treat every value as already 0-1, never divide.
- "percent": always treat every value as 0-100, always divide by 100.
"""


@dataclass(frozen=True)
class NormalizationConfig:
    """Resolves the genuinely ambiguous conversions BUILD 3 refuses to guess."""

    date_input_formats: tuple[str, ...] = ()
    """Additional `datetime.strptime` formats accepted for date fields,
    beyond ISO-8601 `YYYY-MM-DD` (which is always accepted). Empty by
    default: an ambiguous format like `01/02/2026` is rejected unless the
    caller states the convention explicitly here, e.g. `("%d/%m/%Y",)`."""

    decimal_convention: DecimalConvention = "plain"

    probability_scale: ProbabilityScale = "auto"

    extra_status_aliases: dict[str, str] = field(default_factory=dict)
    """Additional raw-status -> `"OPEN"`/`"WON"`/`"LOST"` aliases, merged
    over (and taking precedence over) the built-in table in
    `normalization.status`."""

    default_currency: str | None = None
    """Fallback currency for the dataset when no `currency` column is
    mapped/present, recorded on `DatasetMetadata.default_currency` -- never
    invented per-deal. A per-deal `currency`, when present, always wins."""
