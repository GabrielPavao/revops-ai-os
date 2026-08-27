"""Deterministic status normalization: source status strings -> `DealStatus`.

Only the safe, unambiguous variants documented in the BUILD 3 spec (plus
their obvious Portuguese counterparts) are recognized. Anything else is
rejected rather than guessed -- e.g. a source-specific stage label like
"Contract Sent" says nothing certain about OPEN/WON/LOST and must not be
silently mapped to one.
"""

from __future__ import annotations

from .errors import NormalizationError
from .text import normalize_token

_BUILTIN_STATUS_ALIASES: dict[str, str] = {
    # OPEN
    "open": "OPEN",
    "opened": "OPEN",
    "aberto": "OPEN",
    # WON
    "won": "WON",
    "closed_won": "WON",
    "closedwon": "WON",
    "closed_win": "WON",
    "ganho": "WON",
    "fechado_ganho": "WON",
    "ganha": "WON",
    # LOST
    "lost": "LOST",
    "closed_lost": "LOST",
    "closedlost": "LOST",
    "perdido": "LOST",
    "fechado_perdido": "LOST",
    "perdida": "LOST",
}


def normalize_status(raw: str, extra_aliases: dict[str, str] | None = None) -> str:
    """Return `"OPEN"`, `"WON"`, or `"LOST"`.

    `raw` must be non-blank (blank input is the caller's responsibility to
    intercept -- see `FieldNormalizer`). Raises `NormalizationError` for
    any value not in the built-in table or `extra_aliases`.
    """
    token = normalize_token(raw)
    aliases = _BUILTIN_STATUS_ALIASES
    if extra_aliases:
        merged = dict(_BUILTIN_STATUS_ALIASES)
        merged.update({normalize_token(k): v for k, v in extra_aliases.items()})
        aliases = merged
    if token in aliases:
        return aliases[token]
    raise NormalizationError(
        f"status value {raw!r} is not a recognized OPEN/WON/LOST variant; "
        "configure `extra_status_aliases` if this source uses a different label"
    )
