"""`MappingSuggester`: deterministic header -> canonical-field suggestions.

No LLM, no statistics -- every decision traces back to one of: an exact
name match, a normalized-name/alias match, or a conservative fuzzy match
(`difflib.SequenceMatcher`). Resolution then proceeds tier by tier (EXACT,
then HIGH, then MEDIUM, then LOW): a stronger match always wins a column
outright before any weaker candidate for that same column is even
considered, so an unrelated field's weak fuzzy collision can never drag a
confident match into false ambiguity. Only a genuine tie *within* a tier
becomes an ambiguity that's surfaced instead of silently resolved. See
docs/ingestion/README.md#smart-mapping for the full write-up.
"""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Sequence

from revops_core.models import P0_FIELDS, P1_FIELDS, P2_FIELDS
from revops_core.normalization import normalize_token

from .aliases import CANONICAL_ALIASES
from .confidence import MappingConfidence
from .suggestion import MappingSuggestion, MappingSuggestionResult

_MEDIUM_FUZZY_THRESHOLD = 0.84
_LOW_FUZZY_THRESHOLD = 0.68

_ALL_FIELDS: tuple[str, ...] = (*sorted(P0_FIELDS), *sorted(P1_FIELDS), *sorted(P2_FIELDS))
_TIERS_HIGH_TO_LOW: tuple[MappingConfidence, ...] = (
    MappingConfidence.EXACT,
    MappingConfidence.HIGH,
    MappingConfidence.MEDIUM,
    MappingConfidence.LOW,
)


def _tier_of(field: str) -> str:
    if field in P0_FIELDS:
        return "P0"
    if field in P1_FIELDS:
        return "P1"
    return "P2"


def _confidence_for(header: str, field: str) -> tuple[MappingConfidence, str]:
    if header.strip() == field:
        return MappingConfidence.EXACT, f"header is exactly the canonical field name '{field}'"

    norm_header = normalize_token(header)
    norm_field = normalize_token(field)
    if norm_header == norm_field:
        return MappingConfidence.HIGH, f"normalized header matches canonical field name '{field}'"

    aliases = CANONICAL_ALIASES.get(field, ())
    norm_aliases = {normalize_token(alias): alias for alias in aliases}
    if norm_header in norm_aliases:
        return MappingConfidence.HIGH, f"header matches known alias '{norm_aliases[norm_header]}' for '{field}'"

    candidates = (norm_field, *norm_aliases.keys())
    best_ratio = max((SequenceMatcher(None, norm_header, c).ratio() for c in candidates), default=0.0)
    if best_ratio >= _MEDIUM_FUZZY_THRESHOLD:
        return MappingConfidence.MEDIUM, f"header is a close fuzzy match ({best_ratio:.2f}) for '{field}'"
    if best_ratio >= _LOW_FUZZY_THRESHOLD:
        return MappingConfidence.LOW, f"header is a weak fuzzy match ({best_ratio:.2f}) for '{field}'"
    return MappingConfidence.UNMAPPED, ""


@dataclass(frozen=True)
class _Candidate:
    column: str
    field: str
    confidence: MappingConfidence
    reason: str


class MappingSuggester:
    """Stateless; `suggest` is a pure function of the header list."""

    def suggest(self, headers: Sequence[str]) -> MappingSuggestionResult:
        candidates: list[_Candidate] = []
        for header in headers:
            for field in _ALL_FIELDS:
                confidence, reason = _confidence_for(header, field)
                if confidence is MappingConfidence.UNMAPPED:
                    continue
                candidates.append(_Candidate(header, field, confidence, reason))

        resolved: dict[str, MappingSuggestion] = {}
        column_ambiguities: dict[str, tuple[str, ...]] = {}
        consumed_columns: set[str] = set()

        for tier in _TIERS_HIGH_TO_LOW:
            tier_candidates = [
                c for c in candidates
                if c.confidence is tier and c.field not in resolved and c.column not in consumed_columns
            ]
            if not tier_candidates:
                continue

            by_field: dict[str, list[_Candidate]] = {}
            by_column: dict[str, list[_Candidate]] = {}
            for c in tier_candidates:
                by_field.setdefault(c.field, []).append(c)
                by_column.setdefault(c.column, []).append(c)

            ambiguous_fields = {field for field, cands in by_field.items() if len(cands) > 1}
            contested_columns = {column for column, cands in by_column.items() if len(cands) > 1}
            # A column tied among an ambiguous field's own candidates is
            # withheld this tier even if nothing else claims it, so a
            # lower tier can't silently hand a column to a weaker match
            # while a stronger (if undecided) field still has a claim on it.
            tainted_columns = set(contested_columns)
            for field in ambiguous_fields:
                tainted_columns.update(c.column for c in by_field[field])

            for field in ambiguous_fields:
                columns = tuple(sorted({c.column for c in by_field[field]}))
                resolved[field] = MappingSuggestion(
                    canonical_field=field,
                    tier=_tier_of(field),
                    source_column=None,
                    confidence=MappingConfidence.UNMAPPED,
                    reason=f"ambiguous: columns {list(columns)} are equally plausible ({tier.value}) matches for '{field}'",
                    alternative_columns=columns,
                )

            for column in contested_columns:
                fields = tuple(sorted({c.field for c in by_column[column]}))
                column_ambiguities[column] = fields
                for c in by_column[column]:
                    if c.field in resolved:
                        continue
                    others = tuple(f for f in fields if f != c.field)
                    resolved[c.field] = MappingSuggestion(
                        canonical_field=c.field,
                        tier=_tier_of(c.field),
                        source_column=None,
                        confidence=MappingConfidence.UNMAPPED,
                        reason=f"ambiguous: column '{column}' matches '{c.field}' equally well ({tier.value}) as {list(others)}",
                        alternative_columns=(column,),
                    )

            for c in tier_candidates:
                if c.field in resolved or c.column in tainted_columns:
                    continue
                resolved[c.field] = MappingSuggestion(
                    canonical_field=c.field,
                    tier=_tier_of(c.field),
                    source_column=c.column,
                    confidence=c.confidence,
                    reason=c.reason,
                )

            consumed_columns.update(tainted_columns)
            consumed_columns.update(s.source_column for s in resolved.values() if s.source_column)

        suggestions = tuple(
            resolved.get(
                field,
                MappingSuggestion(
                    canonical_field=field,
                    tier=_tier_of(field),
                    source_column=None,
                    confidence=MappingConfidence.UNMAPPED,
                    reason=f"no source column matched '{field}' or any of its known aliases",
                ),
            )
            for field in _ALL_FIELDS
        )

        used_columns = {s.source_column for s in suggestions if s.source_column}
        unmapped_source_columns = tuple(h for h in headers if h not in used_columns)

        return MappingSuggestionResult(
            suggestions=suggestions,
            column_ambiguities=column_ambiguities,
            unmapped_source_columns=unmapped_source_columns,
        )
