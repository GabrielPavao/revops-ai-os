"""One scorer per `HealthDimension`, each returning a `DimensionScore`.

Every scorer here is a pure function over already-computed BUILD 4/5
outputs (`MetricsReport`, `DataQualityReport`) plus the raw `deals` where a
derived statistic (an aging outlier share, a trend) is not something
BUILD 5 already exposes. None of them mutate their inputs or call an LLM.
"""

from __future__ import annotations

from .aging import score_aging_health
from .close_date import score_close_date_reliability
from .concentration import score_concentration_health
from .data_reliability import score_data_reliability
from .progression import score_progression_health
from .sufficiency import score_pipeline_sufficiency
from .velocity import score_velocity_health

__all__ = [
    "score_progression_health",
    "score_aging_health",
    "score_close_date_reliability",
    "score_pipeline_sufficiency",
    "score_concentration_health",
    "score_velocity_health",
    "score_data_reliability",
]
