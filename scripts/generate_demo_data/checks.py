"""Minimal, planted-property-only calculations.

These are NOT a metrics engine. Each function here computes exactly the
one number needed to verify a single planted anomaly (or its absence), so
that golden_truth.py and the test suite can both call the same code
instead of re-deriving it. Nothing here belongs in `packages/revops_core`
-- that package is reserved for the future deterministic engine
(BUILD 2+); this module is scoped to BUILD 1 test/eval support only.

Every function accepts a list of dict-like rows, where values may be
either the native Python types produced by the generator in-memory, or
the plain strings you get back from `csv.DictReader` after a round-trip
to disk -- both are normalized internally.
"""

from __future__ import annotations

import statistics
from collections import Counter
from datetime import date

from . import config

# Boundary between the "recent" and "historical" cohorts for the
# Proposal-stage dwell-time check. Must stay between the two cohort
# windows problematic.py actually generates (70-110 days for the recent
# cohort, 150-300 days for the historical cohort) so there is no
# ambiguity about which cohort a row belongs to.
PROPOSAL_COHORT_SPLIT_DAYS = 120


def _to_int(value) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def _to_date(value) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def dedupe_by_deal_id(rows):
    """Keep only the first row seen per deal_id.

    Duplicate deal_id rows are themselves a deliberately planted data-
    quality anomaly (see duplicate_deal_ids below) -- every OTHER
    aggregate in this module (pipeline value, win rate, cycle time,
    concentration, staleness, missingness) represents a business total
    over *deals*, and must not silently double-count a deal just because
    its row happens to be duplicated. Deduplicating here keeps that
    anomaly isolated to the one check designed to detect it.
    """
    seen: dict[str, dict] = {}
    for r in rows:
        seen.setdefault(r["deal_id"], r)
    return list(seen.values())


def open_rows(rows):
    return [r for r in dedupe_by_deal_id(rows) if r["status"] == config.STATUS_OPEN]


def closed_rows(rows):
    return [r for r in dedupe_by_deal_id(rows) if r["status"] in (config.STATUS_WON, config.STATUS_LOST)]


def top5_open_concentration(rows) -> float:
    """Fraction of total OPEN pipeline value held by the 5 largest deals."""
    amounts = sorted((_to_int(r["amount"]) for r in open_rows(rows)), reverse=True)
    total = sum(amounts)
    if total == 0:
        return 0.0
    return sum(amounts[:5]) / total


def stale_deal_count(rows, min_days: int = 90) -> int:
    count = 0
    for r in open_rows(rows):
        last_activity = _to_date(r.get("last_activity_at"))
        if last_activity is None:
            continue
        if (config.ANALYSIS_DATE - last_activity).days >= min_days:
            count += 1
    return count


def unrealistic_close_date_count(rows, max_days: int = 14, early_stages=("Qualification", "Discovery")) -> int:
    count = 0
    for r in open_rows(rows):
        if r["stage"] not in early_stages:
            continue
        close = _to_date(r.get("expected_close_date"))
        if close is None:
            continue
        days_out = (close - config.ANALYSIS_DATE).days
        if 0 <= days_out <= max_days:
            count += 1
    return count


def proposal_dwell_by_cohort(rows, split_days: int = PROPOSAL_COHORT_SPLIT_DAYS):
    """Returns (historical_avg_dwell_days, recent_avg_dwell_days) for OPEN
    Proposal-stage deals, where "recent" = created less than `split_days`
    ago and "historical" = created `split_days`+ ago. Returns None for a
    cohort with no members.
    """
    historical, recent = [], []
    for r in open_rows(rows):
        if r["stage"] != "Proposal":
            continue
        created_at = _to_date(r.get("created_at"))
        stage_entered_at = _to_date(r.get("stage_entered_at"))
        if created_at is None or stage_entered_at is None:
            continue
        dwell = (config.ANALYSIS_DATE - stage_entered_at).days
        age = (config.ANALYSIS_DATE - created_at).days
        (recent if age < split_days else historical).append(dwell)
    hist_avg = statistics.mean(historical) if historical else None
    recent_avg = statistics.mean(recent) if recent else None
    return hist_avg, recent_avg


def sales_cycle_by_recency(rows, statuses=(config.STATUS_WON,)):
    """Returns (historical_avg_cycle_days, recent_avg_cycle_days) for
    closed deals with the given status(es), split by closed_at vs.
    config.RECENT_CUTOFF.
    """
    historical, recent = [], []
    for r in closed_rows(rows):
        if r["status"] not in statuses:
            continue
        created_at = _to_date(r.get("created_at"))
        closed_at = _to_date(r.get("closed_at"))
        if created_at is None or closed_at is None:
            continue
        cycle = (closed_at - created_at).days
        (recent if closed_at >= config.RECENT_CUTOFF else historical).append(cycle)
    hist_avg = statistics.mean(historical) if historical else None
    recent_avg = statistics.mean(recent) if recent else None
    return hist_avg, recent_avg


def win_rate_by_recency(rows, source: str | None = None):
    """Returns (historical_win_rate, recent_win_rate) among CLOSED deals,
    split by closed_at vs. config.RECENT_CUTOFF, optionally filtered to a
    single `source`.
    """
    historical = {"won": 0, "total": 0}
    recent = {"won": 0, "total": 0}
    for r in closed_rows(rows):
        if source is not None and r.get("source") != source:
            continue
        closed_at = _to_date(r.get("closed_at"))
        if closed_at is None:
            continue
        bucket = recent if closed_at >= config.RECENT_CUTOFF else historical
        bucket["total"] += 1
        if r["status"] == config.STATUS_WON:
            bucket["won"] += 1
    hist_rate = historical["won"] / historical["total"] if historical["total"] else None
    recent_rate = recent["won"] / recent["total"] if recent["total"] else None
    return hist_rate, recent_rate


def owner_win_rates(rows) -> dict[str, float | None]:
    result = {}
    for owner in config.OWNERS:
        owner_closed = [r for r in closed_rows(rows) if r["owner"] == owner]
        if not owner_closed:
            result[owner] = None
            continue
        won = sum(1 for r in owner_closed if r["status"] == config.STATUS_WON)
        result[owner] = won / len(owner_closed)
    return result


def owner_stale_share(rows) -> dict[str, float]:
    """Each owner's share of all OPEN deals whose last_activity_at is
    >=90 days old (i.e. what fraction of all stale deals belongs to each
    owner)."""
    stale = [
        r for r in open_rows(rows)
        if (last := _to_date(r.get("last_activity_at"))) is not None
        and (config.ANALYSIS_DATE - last).days >= 90
    ]
    total = len(stale)
    counts = Counter(r["owner"] for r in stale)
    return {owner: (counts.get(owner, 0) / total if total else 0.0) for owner in config.OWNERS}


def missing_source_fraction_recent(rows) -> float:
    recent = [
        r for r in dedupe_by_deal_id(rows)
        if (c := _to_date(r.get("created_at"))) is not None and c >= config.RECENT_CUTOFF
    ]
    if not recent:
        return 0.0
    missing = sum(1 for r in recent if not r.get("source"))
    return missing / len(recent)


def duplicate_deal_ids(rows) -> list[str]:
    """Unlike every other function in this module, this one must see the
    RAW (non-deduplicated) rows -- finding duplicates is its entire job."""
    counts = Counter(r["deal_id"] for r in rows)
    return [deal_id for deal_id, n in counts.items() if n > 1]


def invalid_date_count(rows) -> int:
    count = 0
    for r in dedupe_by_deal_id(rows):
        created_at = _to_date(r.get("created_at"))
        expected_close = _to_date(r.get("expected_close_date"))
        if created_at is None or expected_close is None:
            continue
        if expected_close < created_at:
            count += 1
    return count


def high_value_outlier_count(rows, multiplier: float = 6.0) -> int:
    """Counts OPEN deals at or above `multiplier` x the *configured*
    typical deal size (not the sample median). At the default 6x
    (480,000 BRL), this is above the maximum possible naturally-sampled
    amount (Enterprise segment tops out at 450,000 BRL -- see
    config.SEGMENT_AMOUNT_RANGE), so any deal crossing it must be a
    deliberately-planted outlier, never one that landed there by chance.
    """
    threshold = multiplier * config.TYPICAL_DEAL_SIZE
    amounts = [_to_int(r["amount"]) for r in open_rows(rows)]
    return sum(1 for a in amounts if a >= threshold)


def missing_field_fraction(rows, field: str) -> float:
    rows = dedupe_by_deal_id(rows)
    if not rows:
        return 0.0
    missing = sum(1 for r in rows if not r.get(field))
    return missing / len(rows)


def history_depth_days(rows) -> int:
    dates = [_to_date(r.get("created_at")) for r in dedupe_by_deal_id(rows)]
    dates = [d for d in dates if d is not None]
    if not dates:
        return 0
    return (max(dates) - min(dates)).days
