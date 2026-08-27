"""Builder for the "poor-data" dataset.

Deliberately low-quality and shallow: a smaller deal count, only ~60 days
of history, and controlled missingness across several fields. This
dataset exists to test that future analysis correctly reports
INSUFFICIENT_DATA instead of inventing trend conclusions from data that
cannot support them (see docs/data-model/demo-datasets.md).
"""

from __future__ import annotations

import random
from datetime import timedelta

from . import common, config

TOTAL_DEALS = 90
OPEN_COUNT = 55
WON_COUNT = 12
LOST_COUNT = 23

# Only this many days of history exist -- deliberately too shallow for a
# reliable recent-vs-historical trend comparison.
HISTORY_DEPTH_DAYS = 60

OPEN_STAGE_COUNTS = {
    "Qualification": 14,
    "Discovery": 13,
    "Demo": 10,
    "Proposal": 10,
    "Negotiation": 8,
}

MISSING_FRACTIONS = {
    "source": 0.40,
    "last_activity_at": 0.35,
    "stage_entered_at": 0.30,
    "industry": 0.20,
    "region": 0.15,
    "probability": 0.15,
}
LOSS_REASON_MISSING_FRACTION = 0.50


def generate_poor_data(seed: int) -> list[dict]:
    rng = random.Random(seed)
    accounts = common.build_account_pool(rng, count=round(TOTAL_DEALS * 0.8))
    deal_seq = common.Sequencer("NC")
    window_start = config.ANALYSIS_DATE - timedelta(days=HISTORY_DEPTH_DAYS)

    rows: list[dict] = []
    for stage, count in OPEN_STAGE_COUNTS.items():
        for _ in range(count):
            created_at = common.random_date_between(rng, window_start, config.ANALYSIS_DATE - timedelta(days=1))
            rows.append(common.default_open_deal(rng, deal_seq, accounts, stage, created_at))

    for status, count in ((config.STATUS_WON, WON_COUNT), (config.STATUS_LOST, LOST_COUNT)):
        for _ in range(count):
            closed_at = common.random_date_between(rng, window_start, config.ANALYSIS_DATE)
            cycle_days = rng.randint(*config.TYPICAL_SALES_CYCLE_DAYS)
            created_at = max(window_start, closed_at - timedelta(days=cycle_days))
            rows.append(common.default_closed_deal(rng, deal_seq, accounts, status, created_at, closed_at))

    _apply_missingness(rng, rows)
    return rows


def _apply_missingness(rng: random.Random, rows: list[dict]) -> None:
    for field, fraction in MISSING_FRACTIONS.items():
        eligible = list(rows)
        rng.shuffle(eligible)
        n = round(len(eligible) * fraction)
        for row in eligible[:n]:
            row[field] = ""

    lost_rows = [r for r in rows if r["status"] == config.STATUS_LOST]
    rng.shuffle(lost_rows)
    n = round(len(lost_rows) * LOSS_REASON_MISSING_FRACTION)
    for row in lost_rows[:n]:
        row["loss_reason"] = ""
