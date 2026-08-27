"""Shared text-normalization primitives used by mapping and normalization.

`normalize_token` is the single canonical way header/alias/status strings
get compared throughout BUILD 3, so a header like "Última Atividade" and an
alias "ultima_atividade" are recognized as the same token regardless of
accents, case, or punctuation.
"""

from __future__ import annotations

import re
import unicodedata


def normalize_token(value: str) -> str:
    """Fold a raw string into a comparable snake_case token.

    Strips accents, lower-cases, and collapses any run of non-alphanumeric
    characters into a single underscore. Deterministic and locale-free --
    no fuzzy or statistical behavior lives here, see `mapping.suggester`
    for that.
    """
    decomposed = unicodedata.normalize("NFKD", value)
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    lowered = without_accents.strip().lower()
    tokenized = re.sub(r"[^a-z0-9]+", "_", lowered)
    return tokenized.strip("_")


def blank_to_none(value: object) -> str | None:
    """Treat `None` or a whitespace-only string as absent."""
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None
