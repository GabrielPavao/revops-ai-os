"""BUILD 3 smart mapping: deterministic source-column -> canonical-field
suggestions, ambiguity detection, user-confirmed mapping, and P0/P1/P2
coverage reporting. No LLM. See docs/ingestion/README.md#smart-mapping.
"""

from __future__ import annotations

from .aliases import CANONICAL_ALIASES
from .confidence import MappingConfidence
from .confirmed import ConfirmedMapping, confirm_mapping
from .coverage import MappingCoverageReport, build_coverage_report
from .errors import MappingError
from .suggester import MappingSuggester
from .suggestion import MappingSuggestion, MappingSuggestionResult

__all__ = [
    "CANONICAL_ALIASES",
    "MappingConfidence",
    "MappingError",
    "MappingSuggester",
    "MappingSuggestion",
    "MappingSuggestionResult",
    "ConfirmedMapping",
    "confirm_mapping",
    "MappingCoverageReport",
    "build_coverage_report",
]
