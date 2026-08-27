"""The BUILD 5 metric catalog: one `MetricDefinition` per implemented
metric ID (M001-M024), carrying the metadata a consumer (a docs page, a
future Pipeline Doctor, a UI) needs to describe a metric without
inspecting its implementation.

This is a lookup table, not a plugin framework: adding a metric means
adding one `_def(...)` entry here plus one calculation function under
`catalog/` -- nothing here is dynamically discovered or extensible at
runtime.

`catalog/` functions pull `name`/`unit`/`required_fields` from this
registry rather than hardcoding them a second time, so a `MetricResult`'s
metadata can never drift from its own catalog entry.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MetricDefinition:
    metric_id: str
    name: str
    description: str
    formula: str
    required_fields: tuple[str, ...]
    unit: str
    category: str


def _def(
    metric_id: str,
    name: str,
    description: str,
    formula: str,
    required_fields: tuple[str, ...],
    unit: str,
    category: str,
) -> MetricDefinition:
    return MetricDefinition(
        metric_id=metric_id,
        name=name,
        description=description,
        formula=formula,
        required_fields=required_fields,
        unit=unit,
        category=category,
    )


_DEFINITIONS: tuple[MetricDefinition, ...] = (
    _def("M001", "Open Pipeline Value", "Total value of all OPEN deals.",
         "sum(amount for d in deals if d.status == OPEN)", ("amount", "status"), "currency", "pipeline"),
    _def("M002", "Open Deal Count", "Number of OPEN deals.",
         "count(d for d in deals if d.status == OPEN)", ("status",), "count", "pipeline"),
    _def("M003", "Average Open Deal Size", "Mean amount across OPEN deals.",
         "M001 / M002", ("amount", "status"), "currency", "pipeline"),
    _def("M004", "Median Open Deal Size", "Median amount across OPEN deals.",
         "median(amount for d in deals if d.status == OPEN)", ("amount", "status"), "currency", "pipeline"),
    _def("M005", "Win Rate", "Share of closed deals that were won.",
         "WON / (WON + LOST)", ("status",), "ratio", "win_loss"),
    _def("M006", "Loss Rate", "Share of closed deals that were lost.",
         "LOST / (WON + LOST)", ("status",), "ratio", "win_loss"),
    _def("M007", "Average Won Deal Size", "Mean amount across WON deals.",
         "mean(amount for d in deals if d.status == WON)", ("amount", "status"), "currency", "win_loss"),
    _def("M008", "Median Won Deal Size", "Median amount across WON deals.",
         "median(amount for d in deals if d.status == WON)", ("amount", "status"), "currency", "win_loss"),
    _def("M009", "Sales Cycle", "Days from creation to close for WON deals.",
         "closed_at - created_at, for d.status == WON", ("status", "created_at", "closed_at"), "days", "cycle_time"),
    _def("M010", "Stage Aging", "Days OPEN deals have sat in their current stage.",
         "reference_date - stage_entered_at, for d.status == OPEN", ("status", "stage_entered_at"), "days", "aging"),
    _def("M011", "Activity Age", "Days since last activity on OPEN deals.",
         "reference_date - last_activity_at, for d.status == OPEN", ("status", "last_activity_at"), "days", "aging"),
    _def("M012", "Pipeline Concentration", "Share of open pipeline value held by the top 1/3/5 OPEN deals.",
         "sum(top-N amounts) / M001, for N in (1, 3, 5)", ("amount", "status"), "ratio", "concentration"),
    _def("M013", "Pipeline by Stage", "Open deal count, amount, and share of open pipeline per stage.",
         "group M001/M002 by stage", ("amount", "status", "stage"), "currency", "segmentation"),
    _def("M014", "Pipeline by Owner", "Open deal count, amount, and share of open pipeline per owner.",
         "group M001/M002 by owner", ("amount", "status", "owner"), "currency", "segmentation"),
    _def("M015", "Pipeline by Source", "Open deal count and amount per source, for source-populated records.",
         "group M001/M002 by source", ("amount", "status", "source"), "currency", "segmentation"),
    _def("M016", "Pipeline by Segment", "Open deal count, amount, and share of open pipeline per segment.",
         "group M001/M002 by segment", ("amount", "status", "segment"), "currency", "segmentation"),
    _def("M017", "Closed Deals", "Count of WON, LOST, and total closed deals.",
         "count(WON), count(LOST), count(WON) + count(LOST)", ("status",), "count", "win_loss"),
    _def("M018", "Revenue Won", "Sum of amount for WON deals closed within a period.",
         "sum(amount for d in deals if d.status == WON and period.contains(d.closed_at))",
         ("amount", "status", "closed_at"), "currency", "win_loss"),
    _def("M019", "Win Rate by Owner", "Win rate per owner, over that owner's closed deals.",
         "group M005 by owner", ("status", "owner"), "ratio", "segmentation"),
    _def("M020", "Win Rate by Source", "Win rate per source, over that source's closed deals.",
         "group M005 by source", ("status", "source"), "ratio", "segmentation"),
    _def("M021", "Win Rate by Segment", "Win rate per segment, over that segment's closed deals.",
         "group M005 by segment", ("status", "segment"), "ratio", "segmentation"),
    _def("M022", "Sales Cycle by Owner", "Average/median sales cycle per owner, over that owner's WON deals.",
         "group M009 by owner", ("status", "created_at", "closed_at", "owner"), "days", "segmentation"),
    _def("M023", "Sales Cycle by Source", "Average/median sales cycle per source, over that source's WON deals.",
         "group M009 by source", ("status", "created_at", "closed_at", "source"), "days", "segmentation"),
    _def("M024", "Stage Aging by Owner", "Average/median stage aging per owner, over that owner's OPEN deals.",
         "group M010 by owner", ("status", "stage_entered_at", "owner"), "days", "segmentation"),
)

METRIC_REGISTRY: dict[str, MetricDefinition] = {d.metric_id: d for d in _DEFINITIONS}


def get_metric_definition(metric_id: str) -> MetricDefinition:
    return METRIC_REGISTRY[metric_id]
