"""Shared helpers used by every dataset builder.

Kept deliberately small: synthetic-value sampling, id/name generation, and
CSV I/O. No metrics or scoring logic lives here — see ``checks.py`` for the
minimal, planted-property-only calculations used by golden truth and tests.
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from . import config


def fmt_date(value: date | None) -> str:
    """Format a date as YYYY-MM-DD, or "" for a missing/None date."""
    if value is None:
        return ""
    return value.strftime(config.DATE_FORMAT)


def build_account_pool(rng: random.Random, count: int) -> list[tuple[str, str]]:
    """Build `count` unique synthetic (account_id, account_name) pairs."""
    accounts: list[tuple[str, str]] = []
    seen_names: set[str] = set()
    n = 0
    while len(accounts) < count:
        n += 1
        name = "{} {} {}".format(
            rng.choice(config.NAME_WORD_A),
            rng.choice(config.NAME_WORD_B),
            rng.choice(config.NAME_SUFFIX),
        )
        if name in seen_names:
            continue
        seen_names.add(name)
        account_id = f"ACC-{len(accounts) + 1:05d}"
        accounts.append((account_id, name))
    return accounts


def sample_segment(rng: random.Random) -> str:
    return rng.choices(config.SEGMENTS, weights=config.SEGMENT_WEIGHTS, k=1)[0]


def sample_amount(rng: random.Random, segment: str) -> int:
    low, high = config.SEGMENT_AMOUNT_RANGE[segment]
    raw = rng.uniform(low, high)
    return round(raw / 500) * 500


def sample_region(rng: random.Random) -> str:
    return rng.choices(config.REGIONS, weights=config.REGION_WEIGHTS, k=1)[0]


def sample_pipeline(rng: random.Random) -> str:
    return rng.choices(config.PIPELINES, weights=config.PIPELINE_WEIGHTS, k=1)[0]


def sample_source(rng: random.Random) -> str:
    return rng.choice(config.SOURCES)


def sample_channel(rng: random.Random, source: str) -> str:
    return rng.choice(config.SOURCE_CHANNELS[source])


def sample_campaign(rng: random.Random, source: str) -> str:
    if source not in config.CAMPAIGN_SOURCES:
        return ""
    return rng.choice(config.CAMPAIGNS)


def sample_industry(rng: random.Random) -> str:
    return rng.choice(config.INDUSTRIES)


def sample_product(rng: random.Random) -> str:
    return rng.choice(config.PRODUCTS)


def sample_owner(rng: random.Random) -> str:
    return rng.choice(config.OWNERS)


def sample_activity_count(rng: random.Random, stage: str, stale: bool = False) -> int:
    if stale:
        return rng.randint(0, 2)
    if stage in (config.CLOSED_WON_STAGE, config.CLOSED_LOST_STAGE):
        return rng.randint(6, 22)
    base = {
        "Qualification": (2, 6),
        "Discovery": (4, 10),
        "Demo": (5, 12),
        "Proposal": (6, 16),
        "Negotiation": (8, 20),
    }.get(stage, (2, 10))
    return rng.randint(*base)


def sample_loss_reason(rng: random.Random) -> str:
    return rng.choice(config.LOSS_REASONS)


def random_date_between(rng: random.Random, start: date, end: date) -> date:
    """Uniform random date in [start, end], inclusive."""
    span = (end - start).days
    if span <= 0:
        return start
    return start + timedelta(days=rng.randint(0, span))


def new_deal_row(
    *,
    deal_id: str,
    deal_name: str,
    account_id: str,
    account_name: str,
    stage: str,
    amount: int,
    status: str,
    owner: str,
    created_at: date,
    stage_entered_at: date | None,
    expected_close_date: date | None,
    closed_at: date | None,
    last_activity_at: date | None,
    source: str,
    channel: str,
    campaign: str,
    segment: str,
    industry: str,
    product: str,
    pipeline: str,
    probability: int,
    loss_reason: str,
    activity_count: int,
    region: str,
) -> dict[str, Any]:
    """Assemble a single CSV row dict with every data-contract column."""
    return {
        "deal_id": deal_id,
        "deal_name": deal_name,
        "account_id": account_id,
        "account_name": account_name,
        "stage": stage,
        "amount": amount,
        "currency": config.CURRENCY,
        "status": status,
        "owner": owner,
        "created_at": fmt_date(created_at),
        "stage_entered_at": fmt_date(stage_entered_at),
        "expected_close_date": fmt_date(expected_close_date),
        "closed_at": fmt_date(closed_at),
        "last_activity_at": fmt_date(last_activity_at),
        "source": source,
        "channel": channel,
        "campaign": campaign,
        "segment": segment,
        "industry": industry,
        "product": product,
        "pipeline": pipeline,
        "probability": probability,
        "loss_reason": loss_reason,
        "activity_count": activity_count,
        "region": region,
    }


class RoundRobin:
    """Deterministically cycles through a fixed list of items.

    Used instead of random per-row sampling wherever an even distribution
    matters (e.g. owner assignment): with only ~5 owners and a few dozen
    deals each, per-row random choice produces enough sampling noise that
    an unrelated owner can look like an outlier by pure chance. Cycling
    removes that noise so any deliberately-planted skew (owner_bottleneck)
    is the only source of imbalance.
    """

    def __init__(self, items):
        self._items = list(items)
        self._i = 0

    def next(self):
        item = self._items[self._i % len(self._items)]
        self._i += 1
        return item


class Sequencer:
    """Deterministic `PREFIX-00001`-style id generator."""

    def __init__(self, prefix: str, start: int = 1):
        self.prefix = prefix
        self._n = start - 1

    def next(self) -> str:
        self._n += 1
        return f"{self.prefix}-{self._n:05d}"


def default_open_deal(
    rng: random.Random,
    deal_seq: Sequencer,
    accounts: list[tuple[str, str]],
    stage: str,
    created_at: date,
    *,
    dwell_days: int | None = None,
    last_activity_days_ago: int | None = None,
    cycle_days: int | None = None,
    owner: str | None = None,
) -> dict[str, Any]:
    """Build one OPEN deal row with realistic, randomly-sampled defaults.

    Callers may override `dwell_days` (days since entering the current
    stage), `last_activity_days_ago`, `cycle_days` (days from creation to
    expected close), and `owner` (default: uniform random) to shape
    specific cohorts; any field on the returned dict can also be mutated
    directly afterwards.
    """
    account_id, account_name = rng.choice(accounts)
    segment = sample_segment(rng)
    amount = sample_amount(rng, segment)
    source = sample_source(rng)
    channel = sample_channel(rng, source)
    campaign = sample_campaign(rng, source)
    industry = sample_industry(rng)
    product = sample_product(rng)
    pipeline = sample_pipeline(rng)
    region = sample_region(rng)
    if owner is None:
        owner = sample_owner(rng)

    if dwell_days is None:
        dwell_days = rng.randint(3, 20)
    stage_entered_at = max(created_at, config.ANALYSIS_DATE - timedelta(days=dwell_days))

    if cycle_days is None:
        cycle_days = rng.randint(*config.TYPICAL_SALES_CYCLE_DAYS)
    expected_close_date = created_at + timedelta(days=cycle_days)

    if last_activity_days_ago is None:
        last_activity_days_ago = rng.randint(0, 30)
    last_activity_at = max(created_at, config.ANALYSIS_DATE - timedelta(days=last_activity_days_ago))

    activity_count = sample_activity_count(rng, stage)
    deal_id = deal_seq.next()
    deal_name = f"{account_name} - {product}"

    return new_deal_row(
        deal_id=deal_id,
        deal_name=deal_name,
        account_id=account_id,
        account_name=account_name,
        stage=stage,
        amount=amount,
        status=config.STATUS_OPEN,
        owner=owner,
        created_at=created_at,
        stage_entered_at=stage_entered_at,
        expected_close_date=expected_close_date,
        closed_at=None,
        last_activity_at=last_activity_at,
        source=source,
        channel=channel,
        campaign=campaign,
        segment=segment,
        industry=industry,
        product=product,
        pipeline=pipeline,
        probability=config.STAGE_PROBABILITY[stage],
        loss_reason="",
        activity_count=activity_count,
        region=region,
    )


def default_closed_deal(
    rng: random.Random,
    deal_seq: Sequencer,
    accounts: list[tuple[str, str]],
    status: str,
    created_at: date,
    closed_at: date,
    *,
    owner: str | None = None,
) -> dict[str, Any]:
    """Build one WON/LOST deal row with realistic, randomly-sampled defaults."""
    account_id, account_name = rng.choice(accounts)
    segment = sample_segment(rng)
    amount = sample_amount(rng, segment)
    source = sample_source(rng)
    channel = sample_channel(rng, source)
    campaign = sample_campaign(rng, source)
    industry = sample_industry(rng)
    product = sample_product(rng)
    pipeline = sample_pipeline(rng)
    region = sample_region(rng)
    if owner is None:
        owner = sample_owner(rng)

    stage = config.CLOSED_WON_STAGE if status == config.STATUS_WON else config.CLOSED_LOST_STAGE
    loss_reason = sample_loss_reason(rng) if status == config.STATUS_LOST else ""
    activity_count = sample_activity_count(rng, stage)
    deal_id = deal_seq.next()
    deal_name = f"{account_name} - {product}"

    return new_deal_row(
        deal_id=deal_id,
        deal_name=deal_name,
        account_id=account_id,
        account_name=account_name,
        stage=stage,
        amount=amount,
        status=status,
        owner=owner,
        created_at=created_at,
        stage_entered_at=closed_at,
        expected_close_date=created_at + timedelta(days=rng.randint(*config.TYPICAL_SALES_CYCLE_DAYS)),
        closed_at=closed_at,
        last_activity_at=closed_at,
        source=source,
        channel=channel,
        campaign=campaign,
        segment=segment,
        industry=industry,
        product=product,
        pipeline=pipeline,
        probability=config.STAGE_PROBABILITY[stage],
        loss_reason=loss_reason,
        activity_count=activity_count,
        region=region,
    )


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=config.CSV_COLUMNS, restval="")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
