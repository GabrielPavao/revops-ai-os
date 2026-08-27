"""Result types for smart-mapping suggestions.

`MappingSuggester.suggest` (see `mapping.suggester`) always returns exactly
one `MappingSuggestion` per canonical CRDM field (P0 + P1 + P2), so a
caller can render "every field, mapped or not" without special-casing
absence.
"""

from __future__ import annotations

from dataclasses import dataclass

from .confidence import MappingConfidence


@dataclass(frozen=True)
class MappingSuggestion:
    """One canonical field's suggested source column, or the lack of one.

    `source_column` is `None` whenever the field is unmapped *or*
    ambiguous -- callers must not treat "no column chosen" as always
    meaning "column not found"; check `alternative_columns` to tell the
    two apart.
    """

    canonical_field: str
    tier: str  # "P0" | "P1" | "P2"
    source_column: str | None
    confidence: MappingConfidence
    reason: str
    alternative_columns: tuple[str, ...] = ()

    @property
    def is_ambiguous(self) -> bool:
        return self.source_column is None and bool(self.alternative_columns)


@dataclass(frozen=True)
class MappingSuggestionResult:
    """The full suggestion set for one source's headers."""

    suggestions: tuple[MappingSuggestion, ...]
    column_ambiguities: dict[str, tuple[str, ...]]
    """Source column -> the canonical fields it could plausibly map to,
    for columns that were excluded from auto-mapping because they matched
    more than one field equally well."""
    unmapped_source_columns: tuple[str, ...]
    """Source columns not used by any suggestion (no field matched them,
    or they were caught by a column-level ambiguity)."""

    def by_field(self) -> dict[str, MappingSuggestion]:
        return {s.canonical_field: s for s in self.suggestions}

    def ambiguous_fields(self) -> tuple[str, ...]:
        return tuple(s.canonical_field for s in self.suggestions if s.is_ambiguous)

    def mapped_fields(self) -> tuple[str, ...]:
        return tuple(s.canonical_field for s in self.suggestions if s.source_column)
