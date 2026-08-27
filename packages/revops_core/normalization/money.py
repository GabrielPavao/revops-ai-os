"""Deterministic monetary amount normalization -> `decimal.Decimal`.

A plain numeric string (`"47500"`, `"47500.50"`) is always accepted. A
locale-formatted string (thousands separators) is only accepted when the
caller has explicitly stated the convention via
`NormalizationConfig.decimal_convention` -- never inferred from the string
itself, since `1.234` is a different number under a "us" vs "br"
convention.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from .config import NormalizationConfig
from .errors import NormalizationError

# Currency symbols/codes conservatively stripped before parsing. Anything
# else left in the string after stripping causes rejection -- we never
# guess our way past unrecognized characters.
_CURRENCY_SYMBOLS = ("R$", "$", "€", "£")
_LEADING_CODE_RE = re.compile(r"^[A-Za-z]{3}\s+")

_PLAIN_RE = re.compile(r"^-?\d+(\.\d+)?$")
_US_RE = re.compile(r"^-?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?$")
_BR_RE = re.compile(r"^-?(\d{1,3}(\.\d{3})+|\d+)(,\d+)?$")


def _strip_currency_markers(text: str) -> str:
    stripped = text.strip()
    stripped = _LEADING_CODE_RE.sub("", stripped)
    for symbol in _CURRENCY_SYMBOLS:
        stripped = stripped.replace(symbol, "")
    return stripped.strip()


def normalize_amount(raw: str, config: NormalizationConfig) -> Decimal:
    """Parse a non-blank amount string per `config.decimal_convention`."""
    text = _strip_currency_markers(raw)
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()

    if config.decimal_convention == "plain":
        if not _PLAIN_RE.match(text):
            raise NormalizationError(
                f"amount {raw!r} is not a plain numeric value; if this source uses "
                "locale-specific separators, set decimal_convention to 'us' or 'br' explicitly"
            )
        candidate = text
    elif config.decimal_convention == "us":
        if not _US_RE.match(text):
            raise NormalizationError(f"amount {raw!r} does not match the 'us' decimal convention (1,234.56)")
        candidate = text.replace(",", "")
    elif config.decimal_convention == "br":
        if not _BR_RE.match(text):
            raise NormalizationError(f"amount {raw!r} does not match the 'br' decimal convention (1.234,56)")
        candidate = text.replace(".", "").replace(",", ".")
    else:  # pragma: no cover - Literal type keeps this unreachable in practice
        raise NormalizationError(f"unknown decimal_convention {config.decimal_convention!r}")

    try:
        value = Decimal(candidate)
    except InvalidOperation as exc:
        raise NormalizationError(f"amount {raw!r} could not be parsed as a decimal") from exc
    return -value if negative else value
