"""Builder for the "problematic" dataset.

This dataset intentionally plants 12 controlled, testable anomalies (see
docs/data-model/demo-datasets.md and examples/golden_truth/problematic-truth.json
for the authoritative list). Every anomaly is constructed deliberately by
this module -- never left to chance -- and this module returns enough
metadata for golden_truth.py to record exactly what was planted and where.

Anomaly -> where it's built:
  1.  Proposal Bottleneck          -> _build_proposal_cohorts
  2.  Outbound Conversion Deterior. -> _build_closed_deals (source mix)
  3.  Pipeline Concentration        -> _apply_concentration
  4.  Stale Deals                   -> _build_open_stage (stale_indices)
  5.  Unrealistic Close Dates       -> _build_open_stage (unrealistic_indices)
  6.  Sales Cycle Deterioration     -> _build_closed_deals (cycle ranges)
  7.  Owner Bottleneck              -> _apply_owner_bottleneck
  8.  Missing Source Data           -> _apply_missing_source
  9.  Duplicate Records             -> _apply_duplicates
  10. Invalid Dates                 -> _apply_invalid_dates
  11. High-value Outliers           -> _apply_concentration (same 5 deals)
  12. Win Rate Deterioration        -> _build_closed_deals (won/lost counts)
"""

from __future__ import annotations

import random
from datetime import date, timedelta

from . import common, config

# --- OPEN deal allocation -------------------------------------------------
OPEN_STAGE_COUNTS = {
    "Qualification": 25,
    "Discovery": 25,
    "Demo": 20,
    "Negotiation": 25,
}
PROPOSAL_HISTORICAL_COUNT = 15
PROPOSAL_RECENT_COUNT = 20

STALE_PER_STAGE = 5  # from Qualification, Discovery, Demo, Negotiation -> 20 total
STALE_DAYS_RANGE = (90, 180)

UNREALISTIC_CLOSE_PER_STAGE = 5  # from Qualification, Discovery -> 10 total
UNREALISTIC_CLOSE_DAYS_RANGE = (3, 14)

CONCENTRATION_COUNT = 5
CONCENTRATION_TARGET_FRACTION = 0.40  # midpoint of the required 35-45% band

DUPLICATE_COUNT = 3
INVALID_DATE_COUNT = 4
INVALID_DATE_DAYS_RANGE = (5, 20)

MISSING_SOURCE_FRACTION = 0.18

OWNER_BOTTLENECK_OWNER = "Diego"
OWNER_BOTTLENECK_STALE_COUNT = 8
OWNER_BOTTLENECK_LOST_COUNT = 15
OWNER_BOTTLENECK_WON_COUNT = 3

# --- CLOSED deal allocation (win-rate deterioration) ----------------------
# historical: 110 closed, 42 WON (38%) / 68 LOST
# recent:      60 closed, 12 WON (20%) / 48 LOST  <- deterioration
HISTORICAL_WON = 42
HISTORICAL_LOST = 68
RECENT_WON = 12
RECENT_LOST = 48

# Outbound-source subset of the above (conversion deterioration, anomaly #2)
HIST_WON_OUTBOUND = 7
HIST_LOST_OUTBOUND = 13
RECENT_WON_OUTBOUND = 1
RECENT_LOST_OUTBOUND = 14

# Sales cycle deterioration (anomaly #6): recent WON take materially longer
HISTORICAL_WON_CYCLE_RANGE = (45, 70)
RECENT_WON_CYCLE_RANGE = (85, 130)
LOST_CYCLE_RANGE = (30, 90)

TOTAL_OPEN = (
    sum(OPEN_STAGE_COUNTS.values()) + PROPOSAL_HISTORICAL_COUNT + PROPOSAL_RECENT_COUNT
)
TOTAL_CLOSED = HISTORICAL_WON + HISTORICAL_LOST + RECENT_WON + RECENT_LOST
TOTAL_UNIQUE_DEALS = TOTAL_OPEN + TOTAL_CLOSED


def generate_problematic(seed: int) -> tuple[list[dict], dict]:
    """Returns (rows, truth_meta). truth_meta carries the concrete facts
    golden_truth.py needs (thresholds used, affected deal_ids, etc.)."""
    rng = random.Random(seed)
    accounts = common.build_account_pool(rng, count=round(TOTAL_UNIQUE_DEALS * 0.75))
    deal_seq = common.Sequencer("NC")
    meta: dict = {}

    # Round-robin (not random-per-row) owner assignment removes sampling
    # noise so the only owner imbalance in the data is the one we plant
    # deliberately below. Diego is excluded from the closed-deal round
    # robin entirely -- his whole closed-deal population is the forced,
    # deliberately-weak one applied in _apply_owner_bottleneck.
    open_owner_rr = common.RoundRobin(config.OWNERS)
    closed_owner_rr = common.RoundRobin([o for o in config.OWNERS if o != OWNER_BOTTLENECK_OWNER])

    rows: list[dict] = []
    stale_rows: list[dict] = []
    unrealistic_rows: list[dict] = []
    negotiation_rows: list[dict] = []

    # Stale deals are planted across every open stage here (Qualification,
    # Discovery, Demo, Negotiation); Proposal is handled separately below
    # since it already carries the dwell-based bottleneck signal.
    for stage, count in OPEN_STAGE_COUNTS.items():
        unrealistic_idx = (
            set(range(STALE_PER_STAGE, STALE_PER_STAGE + UNREALISTIC_CLOSE_PER_STAGE))
            if stage in ("Qualification", "Discovery")
            else set()
        )
        stage_rows, stale_stage_rows, unrealistic_stage_rows = _build_open_stage(
            rng, deal_seq, accounts, stage, count, open_owner_rr,
            stale_indices=set(range(STALE_PER_STAGE)),
            unrealistic_indices=unrealistic_idx,
        )
        rows.extend(stage_rows)
        stale_rows.extend(stale_stage_rows)
        unrealistic_rows.extend(unrealistic_stage_rows)
        if stage == "Negotiation":
            negotiation_rows = stage_rows

    proposal_rows = _build_proposal_cohorts(rng, deal_seq, accounts, open_owner_rr)
    rows.extend(proposal_rows)

    # All OPEN deals now exist -> safe to size the concentration/outlier
    # cohort against the true total open pipeline value.
    concentration_meta = _apply_concentration(rows, negotiation_rows)

    closed_rows, closed_meta = _build_closed_deals(rng, deal_seq, accounts, closed_owner_rr)
    rows.extend(closed_rows)

    owner_meta = _apply_owner_bottleneck(stale_rows, closed_rows, closed_meta)
    missing_source_meta = _apply_missing_source(rows)
    invalid_date_rows = [r for r in rows if r["status"] == config.STATUS_OPEN and r["stage"] == "Demo"]
    invalid_date_meta = _apply_invalid_dates(rng, invalid_date_rows)
    duplicate_meta = _apply_duplicates(rng, rows)

    meta.update(
        proposal_bottleneck={
            "historical_count": PROPOSAL_HISTORICAL_COUNT,
            "recent_count": PROPOSAL_RECENT_COUNT,
        },
        conversion_deterioration=closed_meta["conversion_deterioration"],
        concentration=concentration_meta,
        stale_deals={
            "deal_ids": [r["deal_id"] for r in stale_rows],
            "min_days_inactive": STALE_DAYS_RANGE[0],
        },
        unrealistic_close_dates={
            "deal_ids": [r["deal_id"] for r in unrealistic_rows],
        },
        sales_cycle_deterioration=closed_meta["sales_cycle_deterioration"],
        owner_bottleneck=owner_meta,
        missing_source=missing_source_meta,
        duplicates=duplicate_meta,
        invalid_dates=invalid_date_meta,
        win_rate_deterioration=closed_meta["win_rate_deterioration"],
    )

    return rows, meta


def _build_open_stage(rng, deal_seq, accounts, stage, count, owner_rr, *, stale_indices, unrealistic_indices):
    rows, stale_rows, unrealistic_rows = [], [], []
    for i in range(count):
        is_stale = i in stale_indices
        if is_stale:
            # Must be created well before the stale window (90-180 days
            # ago) so last_activity_at isn't clipped back up to
            # created_at, which would silently undo the plant.
            created_at = common.random_date_between(
                rng, config.WINDOW_START, config.ANALYSIS_DATE - timedelta(days=200)
            )
        else:
            created_at = common.random_date_between(rng, config.WINDOW_START, config.ANALYSIS_DATE - timedelta(days=5))
        row = common.default_open_deal(
            rng, deal_seq, accounts, stage, created_at,
            dwell_days=rng.randint(3, 20),
            last_activity_days_ago=rng.randint(*STALE_DAYS_RANGE) if is_stale else rng.randint(0, 30),
            cycle_days=rng.randint(*config.TYPICAL_SALES_CYCLE_DAYS),
            owner=owner_rr.next(),
        )
        if is_stale:
            row["activity_count"] = common.sample_activity_count(rng, stage, stale=True)
            stale_rows.append(row)
        if i in unrealistic_indices:
            close_date = config.ANALYSIS_DATE + timedelta(days=rng.randint(*UNREALISTIC_CLOSE_DAYS_RANGE))
            row["expected_close_date"] = common.fmt_date(close_date)
            unrealistic_rows.append(row)
        elif stage in ("Qualification", "Discovery"):
            # This deal was NOT chosen to plant the unrealistic-close-date
            # anomaly -- make sure it doesn't trip that check by chance,
            # so the planted count and the detected count always match
            # exactly (no incidental/ambiguous extras in golden truth).
            close_date = date.fromisoformat(row["expected_close_date"])
            days_out = (close_date - config.ANALYSIS_DATE).days
            if 0 <= days_out <= UNREALISTIC_CLOSE_DAYS_RANGE[1]:
                row["expected_close_date"] = common.fmt_date(close_date + timedelta(days=30))
        rows.append(row)
    return rows, stale_rows, unrealistic_rows


def _build_proposal_cohorts(rng, deal_seq, accounts, owner_rr) -> list[dict]:
    rows = []
    # Historical cohort: created long ago, but currently dwelling in
    # Proposal only briefly -- the healthy baseline.
    for _ in range(PROPOSAL_HISTORICAL_COUNT):
        created_at = common.random_date_between(
            rng,
            config.ANALYSIS_DATE - timedelta(days=300),
            config.ANALYSIS_DATE - timedelta(days=150),
        )
        rows.append(
            common.default_open_deal(
                rng, deal_seq, accounts, "Proposal", created_at,
                dwell_days=rng.randint(8, 20),
                last_activity_days_ago=rng.randint(0, 25),
                owner=owner_rr.next(),
            )
        )
    # Recent cohort: created recently, but already stalled in Proposal for
    # much longer than the historical cohort -- the planted bottleneck.
    for _ in range(PROPOSAL_RECENT_COUNT):
        created_at = common.random_date_between(
            rng,
            config.ANALYSIS_DATE - timedelta(days=110),
            config.ANALYSIS_DATE - timedelta(days=70),
        )
        rows.append(
            common.default_open_deal(
                rng, deal_seq, accounts, "Proposal", created_at,
                dwell_days=rng.randint(35, 55),
                last_activity_days_ago=rng.randint(0, 20),
                owner=owner_rr.next(),
            )
        )
    return rows


def _closed_group(rng, deal_seq, accounts, owner_rr, status, count, window_start, window_end, cycle_range, *, source_override=None, source_rr=None):
    rows = []
    for _ in range(count):
        closed_at = common.random_date_between(rng, window_start, window_end)
        cycle_days = rng.randint(*cycle_range)
        created_at = closed_at - timedelta(days=cycle_days)
        if created_at < config.WINDOW_START:
            created_at = config.WINDOW_START
        row = common.default_closed_deal(rng, deal_seq, accounts, status, created_at, closed_at, owner=owner_rr.next())
        if source_override:
            src = source_override
        elif source_rr is not None:
            # Round-robin, not random-per-row: with 6 remaining sources
            # split across 4 recency/status buckets, a random choice
            # leaves some (source, bucket) samples small enough (2-6
            # deals) that a source can swing 50+ points by pure chance
            # and look like an undocumented, incidental deterioration.
            src = source_rr.next()
        else:
            src = None
        if src:
            row["source"] = src
            row["channel"] = common.sample_channel(rng, src)
            row["campaign"] = common.sample_campaign(rng, src)
        rows.append(row)
    return rows


def _build_closed_deals(rng, deal_seq, accounts, owner_rr) -> tuple[list[dict], dict]:
    rows = []
    other_source_rr = common.RoundRobin([s for s in config.SOURCES if s != "Outbound"])
    # random_date_between samples inclusive of both endpoints, so the
    # historical window must stop one day short of RECENT_CUTOFF -- every
    # recency check downstream classifies closed_at >= RECENT_CUTOFF as
    # "recent", and a historical-cohort deal landing exactly on that date
    # would otherwise get silently reclassified, drifting sample sizes
    # and win rates by RNG luck.
    historical_window_end = config.RECENT_CUTOFF - timedelta(days=1)

    hist_won_outbound = _closed_group(
        rng, deal_seq, accounts, owner_rr, config.STATUS_WON, HIST_WON_OUTBOUND,
        config.WINDOW_START, historical_window_end, HISTORICAL_WON_CYCLE_RANGE,
        source_override="Outbound",
    )
    hist_won_other = _closed_group(
        rng, deal_seq, accounts, owner_rr, config.STATUS_WON, HISTORICAL_WON - HIST_WON_OUTBOUND,
        config.WINDOW_START, historical_window_end, HISTORICAL_WON_CYCLE_RANGE,
        source_rr=other_source_rr,
    )
    hist_lost_outbound = _closed_group(
        rng, deal_seq, accounts, owner_rr, config.STATUS_LOST, HIST_LOST_OUTBOUND,
        config.WINDOW_START, historical_window_end, LOST_CYCLE_RANGE,
        source_override="Outbound",
    )
    hist_lost_other = _closed_group(
        rng, deal_seq, accounts, owner_rr, config.STATUS_LOST, HISTORICAL_LOST - HIST_LOST_OUTBOUND,
        config.WINDOW_START, historical_window_end, LOST_CYCLE_RANGE,
        source_rr=other_source_rr,
    )
    recent_won_outbound = _closed_group(
        rng, deal_seq, accounts, owner_rr, config.STATUS_WON, RECENT_WON_OUTBOUND,
        config.RECENT_CUTOFF, config.ANALYSIS_DATE, RECENT_WON_CYCLE_RANGE,
        source_override="Outbound",
    )
    recent_won_other = _closed_group(
        rng, deal_seq, accounts, owner_rr, config.STATUS_WON, RECENT_WON - RECENT_WON_OUTBOUND,
        config.RECENT_CUTOFF, config.ANALYSIS_DATE, RECENT_WON_CYCLE_RANGE,
        source_rr=other_source_rr,
    )
    recent_lost_outbound = _closed_group(
        rng, deal_seq, accounts, owner_rr, config.STATUS_LOST, RECENT_LOST_OUTBOUND,
        config.RECENT_CUTOFF, config.ANALYSIS_DATE, LOST_CYCLE_RANGE,
        source_override="Outbound",
    )
    recent_lost_other = _closed_group(
        rng, deal_seq, accounts, owner_rr, config.STATUS_LOST, RECENT_LOST - RECENT_LOST_OUTBOUND,
        config.RECENT_CUTOFF, config.ANALYSIS_DATE, LOST_CYCLE_RANGE,
        source_rr=other_source_rr,
    )

    rows = (
        hist_won_outbound + hist_won_other + hist_lost_outbound + hist_lost_other
        + recent_won_outbound + recent_won_other + recent_lost_outbound + recent_lost_other
    )

    meta = {
        "win_rate_deterioration": {
            "historical_won": HISTORICAL_WON,
            "historical_lost": HISTORICAL_LOST,
            "recent_won": RECENT_WON,
            "recent_lost": RECENT_LOST,
        },
        "conversion_deterioration": {
            "source": "Outbound",
            "historical_won": HIST_WON_OUTBOUND,
            "historical_lost": HIST_LOST_OUTBOUND,
            "recent_won": RECENT_WON_OUTBOUND,
            "recent_lost": RECENT_LOST_OUTBOUND,
        },
        "sales_cycle_deterioration": {
            "historical_won_deal_ids": [r["deal_id"] for r in hist_won_outbound + hist_won_other],
            "recent_won_deal_ids": [r["deal_id"] for r in recent_won_outbound + recent_won_other],
        },
        "lost_deal_ids": [r["deal_id"] for r in hist_lost_outbound + hist_lost_other + recent_lost_outbound + recent_lost_other],
        "won_deal_ids": [r["deal_id"] for r in hist_won_outbound + hist_won_other + recent_won_outbound + recent_won_other],
    }
    return rows, meta


def _apply_concentration(open_rows: list[dict], negotiation_rows: list[dict]) -> dict:
    """Sizes 5 pre-selected Negotiation-stage OPEN deals so that they land
    at CONCENTRATION_TARGET_FRACTION of *total* open pipeline value.

    These same 5 deals also satisfy the "high-value outliers" anomaly
    (#11): by construction they land far above the typical deal size.
    """
    chosen = negotiation_rows[:CONCENTRATION_COUNT]
    chosen_ids = {r["deal_id"] for r in chosen}
    rest_sum = sum(r["amount"] for r in open_rows if r["deal_id"] not in chosen_ids)

    f = CONCENTRATION_TARGET_FRACTION
    top5_sum = round(rest_sum * f / (1 - f))
    weights = [0.30, 0.24, 0.20, 0.15, 0.11]
    amounts = [round(top5_sum * w / 500) * 500 for w in weights]
    # Fix up rounding drift on the largest deal so the sum is exact.
    amounts[0] += top5_sum - sum(amounts)
    for row, amount in zip(chosen, amounts):
        row["amount"] = amount

    total_open_value = rest_sum + sum(amounts)
    actual_fraction = sum(amounts) / total_open_value if total_open_value else 0.0

    return {
        "chosen_deal_ids": [r["deal_id"] for r in chosen],
        "target_fraction": f,
        "actual_fraction_at_generation_time": round(actual_fraction, 4),
    }


def _apply_owner_bottleneck(stale_rows: list[dict], closed_rows: list[dict], closed_meta: dict) -> dict:
    for row in stale_rows[:OWNER_BOTTLENECK_STALE_COUNT]:
        row["owner"] = OWNER_BOTTLENECK_OWNER

    by_id = {r["deal_id"]: r for r in closed_rows}
    lost_ids = closed_meta["lost_deal_ids"][:OWNER_BOTTLENECK_LOST_COUNT]
    won_ids = closed_meta["won_deal_ids"][:OWNER_BOTTLENECK_WON_COUNT]
    for deal_id in lost_ids + won_ids:
        by_id[deal_id]["owner"] = OWNER_BOTTLENECK_OWNER

    return {
        "owner": OWNER_BOTTLENECK_OWNER,
        "stale_deal_ids": [r["deal_id"] for r in stale_rows[:OWNER_BOTTLENECK_STALE_COUNT]],
        "forced_lost_deal_ids": lost_ids,
        "forced_won_deal_ids": won_ids,
    }


def _apply_missing_source(rows: list[dict]) -> dict:
    recent_relevant = [r for r in rows if r["created_at"] and r["created_at"] >= common.fmt_date(config.RECENT_CUTOFF)]
    recent_relevant.sort(key=lambda r: r["deal_id"])
    n = round(len(recent_relevant) * MISSING_SOURCE_FRACTION)
    affected = recent_relevant[:n]
    for row in affected:
        row["source"] = ""
    return {
        "recent_relevant_count": len(recent_relevant),
        "affected_count": n,
        "affected_deal_ids": [r["deal_id"] for r in affected],
        "target_fraction": MISSING_SOURCE_FRACTION,
    }


def _apply_invalid_dates(rng, candidate_rows: list[dict]) -> dict:
    chosen = candidate_rows[:INVALID_DATE_COUNT]
    for row in chosen:
        created_at = date.fromisoformat(row["created_at"])
        invalid_close = created_at - timedelta(days=rng.randint(*INVALID_DATE_DAYS_RANGE))
        row["expected_close_date"] = common.fmt_date(invalid_close)
    return {"deal_ids": [r["deal_id"] for r in chosen]}


def _apply_duplicates(rng, rows: list[dict]) -> dict:
    step = max(1, len(rows) // (DUPLICATE_COUNT + 1))
    indices = [step * (i + 1) for i in range(DUPLICATE_COUNT)]
    duplicated_ids = []
    for idx in indices:
        idx = min(idx, len(rows) - 1)
        original = rows[idx]
        rows.append(dict(original))
        duplicated_ids.append(original["deal_id"])
    return {"deal_ids": duplicated_ids}
