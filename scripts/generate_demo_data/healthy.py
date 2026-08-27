"""Builder for the "healthy" reference dataset.

Represents a relatively healthy B2B sales operation: reasonable stage
progression, a stable win rate, no artificial bottlenecks or
concentration, and complete data. No critical anomaly is planted here on
purpose -- this dataset exists so the future Pipeline Doctor has a
negative control: a dataset it should NOT flag as having critical
problems.
"""

from __future__ import annotations

import random
from datetime import timedelta

from . import common, config

# OPEN deals per stage (sums to 130)
OPEN_STAGE_COUNTS = {
    "Qualification": 26,
    "Discovery": 26,
    "Demo": 22,
    "Proposal": 28,
    "Negotiation": 28,
}

# CLOSED deals, split historical/recent with a *stable* win rate (~35%)
HISTORICAL_WON = 39
HISTORICAL_LOST = 71
RECENT_WON = 21
RECENT_LOST = 39

TOTAL_DEALS = (
    sum(OPEN_STAGE_COUNTS.values())
    + HISTORICAL_WON
    + HISTORICAL_LOST
    + RECENT_WON
    + RECENT_LOST
)


def generate_healthy(seed: int) -> list[dict]:
    rng = random.Random(seed)
    accounts = common.build_account_pool(rng, count=round(TOTAL_DEALS * 0.75))
    deal_seq = common.Sequencer("NC")
    # Round-robin (not random-per-row) owner assignment: with only 5
    # owners and a few dozen deals each, per-row random choice produces
    # enough noise that one owner can look like an outlier purely by
    # chance -- which this "no accidental anomalies" dataset must avoid.
    owner_rr = common.RoundRobin(config.OWNERS)
    # Same reasoning as owner_rr: per-row random source assignment leaves
    # some source's recent-vs-historical closed-deal count small enough
    # (a handful of deals) that its win rate can swing wildly by chance
    # and look like a planted deterioration that was never intended.
    source_rr = common.RoundRobin(config.SOURCES)
    rows: list[dict] = []

    # --- OPEN deals -------------------------------------------------
    for stage, count in OPEN_STAGE_COUNTS.items():
        for _ in range(count):
            created_at = common.random_date_between(rng, config.WINDOW_START, config.ANALYSIS_DATE - timedelta(days=5))
            row = common.default_open_deal(
                rng,
                deal_seq,
                accounts,
                stage,
                created_at,
                dwell_days=rng.randint(3, 22),
                last_activity_days_ago=rng.randint(0, 30),
                cycle_days=rng.randint(*config.TYPICAL_SALES_CYCLE_DAYS),
                owner=owner_rr.next(),
            )
            rows.append(row)

    _avoid_accidental_unrealistic_close_dates(rows)

    # --- CLOSED deals -------------------------------------------------
    rows.extend(
        _build_closed_cohort(
            rng, deal_seq, accounts, owner_rr, source_rr,
            won=HISTORICAL_WON, lost=HISTORICAL_LOST,
            # -1 day: random_date_between is inclusive of both endpoints,
            # and every recency check classifies closed_at >= RECENT_CUTOFF
            # as "recent" -- without this, a historical deal landing
            # exactly on the cutoff would get silently reclassified.
            window_start=config.WINDOW_START, window_end=config.RECENT_CUTOFF - timedelta(days=1),
        )
    )
    rows.extend(
        _build_closed_cohort(
            rng, deal_seq, accounts, owner_rr, source_rr,
            won=RECENT_WON, lost=RECENT_LOST,
            window_start=config.RECENT_CUTOFF, window_end=config.ANALYSIS_DATE,
        )
    )

    return rows


def _build_closed_cohort(rng, deal_seq, accounts, owner_rr, source_rr, *, won, lost, window_start, window_end) -> list[dict]:
    rows = []
    for status, n in ((config.STATUS_WON, won), (config.STATUS_LOST, lost)):
        for _ in range(n):
            closed_at = common.random_date_between(rng, window_start, window_end)
            cycle_days = rng.randint(*config.TYPICAL_SALES_CYCLE_DAYS)
            created_at = closed_at - timedelta(days=cycle_days)
            if created_at < config.WINDOW_START:
                created_at = config.WINDOW_START
            row = common.default_closed_deal(
                rng, deal_seq, accounts, status, created_at, closed_at, owner=owner_rr.next()
            )
            source = source_rr.next()
            row["source"] = source
            row["channel"] = common.sample_channel(rng, source)
            row["campaign"] = common.sample_campaign(rng, source)
            rows.append(row)
    return rows


def _avoid_accidental_unrealistic_close_dates(rows: list[dict]) -> None:
    """Push out any early-stage OPEN deal whose close date randomly landed
    within the "unrealistically close" window used by the problematic
    dataset's planted anomaly, so the healthy dataset never trips it by
    chance.
    """
    from datetime import date as _date

    for row in rows:
        if row["stage"] not in ("Qualification", "Discovery") or row["status"] != config.STATUS_OPEN:
            continue
        close = _date.fromisoformat(row["expected_close_date"])
        days_out = (close - config.ANALYSIS_DATE).days
        if 0 <= days_out <= 14:
            row["expected_close_date"] = common.fmt_date(close + timedelta(days=45))
