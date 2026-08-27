"""Builds the machine-readable golden-truth JSON files.

Golden truth exists for evaluation and testing only. Nothing in the
(future) analysis/agent pipeline may read these files at analysis time --
they document what was intentionally planted (or intentionally NOT
planted) so tests can verify the generator did its job.
"""

from __future__ import annotations

from . import checks, config, poor_data, problematic

SCHEMA_VERSION = 1


def _finding(id_, expected, severity, description, **metric):
    finding = {
        "id": id_,
        "expected": expected,
        "severity": severity,
        "description": description,
    }
    if metric:
        finding["metric"] = metric
    return finding


def build_problematic_truth(rows: list[dict], meta: dict) -> dict:
    hist_dwell, recent_dwell = checks.proposal_dwell_by_cohort(rows)
    hist_ob_rate, recent_ob_rate = checks.win_rate_by_recency(rows, source="Outbound")
    concentration_ratio = checks.top5_open_concentration(rows)
    stale_count = checks.stale_deal_count(rows)
    unrealistic_count = checks.unrealistic_close_date_count(rows)
    hist_cycle, recent_cycle = checks.sales_cycle_by_recency(rows)
    owner_rates = checks.owner_win_rates(rows)
    owner_stale = checks.owner_stale_share(rows)
    missing_source_frac = checks.missing_source_fraction_recent(rows)
    duplicate_ids = checks.duplicate_deal_ids(rows)
    invalid_count = checks.invalid_date_count(rows)
    outlier_count = checks.high_value_outlier_count(rows)
    hist_win_rate, recent_win_rate = checks.win_rate_by_recency(rows)

    findings = [
        _finding(
            "proposal_bottleneck", True, "high",
            "Recent deals (created <120 days ago) spend materially longer "
            "in the Proposal stage than the historical baseline.",
            historical_avg_dwell_days=hist_dwell, recent_avg_dwell_days=recent_dwell,
            cohort_sizes=meta["proposal_bottleneck"],
        ),
        _finding(
            "outbound_conversion_deterioration", True, "high",
            "Outbound win rate has dropped materially in the recent window "
            "(last 90 days) compared with its historical rate.",
            historical_win_rate=hist_ob_rate, recent_win_rate=recent_ob_rate,
            **meta["conversion_deterioration"],
        ),
        _finding(
            "pipeline_concentration", True, "high",
            "The top 5 open opportunities represent ~35-45% of total open "
            "pipeline value.",
            top5_fraction=concentration_ratio, target_range=[0.35, 0.45],
            deal_ids=meta["concentration"]["chosen_deal_ids"],
        ),
        _finding(
            "stale_deals", True, "medium",
            "A meaningful group of OPEN deals has last_activity_at at "
            "least 90 days old.",
            stale_deal_count=stale_count,
            deal_ids=meta["stale_deals"]["deal_ids"],
        ),
        _finding(
            "unrealistic_close_dates", True, "medium",
            "Some early-stage (Qualification/Discovery) OPEN deals have "
            "expected_close_date within 14 days of the analysis date.",
            count=unrealistic_count,
            deal_ids=meta["unrealistic_close_dates"]["deal_ids"],
        ),
        _finding(
            "sales_cycle_deterioration", True, "high",
            "Recent WON deals took materially longer to close than "
            "historical WON deals.",
            historical_avg_cycle_days=hist_cycle, recent_avg_cycle_days=recent_cycle,
        ),
        _finding(
            "owner_bottleneck", True, "medium",
            f"Owner '{meta['owner_bottleneck']['owner']}' shows elevated "
            "deal aging and a materially weaker win rate than other owners.",
            owner=meta["owner_bottleneck"]["owner"],
            owner_win_rates=owner_rates, owner_stale_share=owner_stale,
        ),
        _finding(
            "missing_source_data", True, "low",
            "Approximately 18% of recently-created deals have a missing "
            "source value.",
            fraction=missing_source_frac, target_fraction=0.18,
            deal_ids=meta["missing_source"]["affected_deal_ids"],
        ),
        _finding(
            "duplicate_records", True, "low",
            "A small controlled number of deal_ids appear more than once.",
            duplicate_deal_ids=duplicate_ids,
        ),
        _finding(
            "invalid_dates", True, "medium",
            "A small controlled number of deals have expected_close_date "
            "earlier than created_at.",
            count=invalid_count,
            deal_ids=meta["invalid_dates"]["deal_ids"],
        ),
        _finding(
            "high_value_outliers", True, "low",
            "2-3+ open opportunities are materially above the typical "
            "deal size.",
            count=outlier_count,
            deal_ids=meta["concentration"]["chosen_deal_ids"],
        ),
        _finding(
            "win_rate_deterioration", True, "high",
            "Recent closed deals show a meaningfully lower win rate than "
            "historical closed deals.",
            historical_win_rate=hist_win_rate, recent_win_rate=recent_win_rate,
        ),
    ]

    return {
        "schema_version": SCHEMA_VERSION,
        "dataset": "demo-b2b-problematic.csv",
        "purpose": "evaluation-only; not read by the analysis pipeline",
        "company": config.COMPANY_NAME,
        "analysis_date": config.ANALYSIS_DATE.isoformat(),
        "recent_cutoff": config.RECENT_CUTOFF.isoformat(),
        "findings": findings,
    }


def build_healthy_truth(rows: list[dict]) -> dict:
    hist_dwell, recent_dwell = checks.proposal_dwell_by_cohort(rows)
    hist_ob_rate, recent_ob_rate = checks.win_rate_by_recency(rows, source="Outbound")
    concentration_ratio = checks.top5_open_concentration(rows)
    stale_count = checks.stale_deal_count(rows)
    unrealistic_count = checks.unrealistic_close_date_count(rows)
    hist_cycle, recent_cycle = checks.sales_cycle_by_recency(rows)
    hist_win_rate, recent_win_rate = checks.win_rate_by_recency(rows)
    duplicate_ids = checks.duplicate_deal_ids(rows)
    invalid_count = checks.invalid_date_count(rows)

    findings = [
        _finding(
            "proposal_bottleneck", False, "none",
            "Proposal dwell time should be similar between recent and "
            "historical cohorts.",
            historical_avg_dwell_days=hist_dwell, recent_avg_dwell_days=recent_dwell,
        ),
        _finding(
            "outbound_conversion_deterioration", False, "none",
            "Outbound win rate should be stable across time.",
            historical_win_rate=hist_ob_rate, recent_win_rate=recent_ob_rate,
        ),
        _finding(
            "pipeline_concentration", False, "none",
            "Top 5 open deals should not dominate open pipeline value.",
            top5_fraction=concentration_ratio,
        ),
        _finding(
            "stale_deals", False, "none",
            "No meaningful cluster of stale OPEN deals is expected.",
            stale_deal_count=stale_count,
        ),
        _finding(
            "unrealistic_close_dates", False, "none",
            "No early-stage deals with unrealistically-soon close dates "
            "are expected.",
            count=unrealistic_count,
        ),
        _finding(
            "sales_cycle_deterioration", False, "none",
            "Sales cycle length should be stable across time.",
            historical_avg_cycle_days=hist_cycle, recent_avg_cycle_days=recent_cycle,
        ),
        _finding(
            "owner_bottleneck", False, "none",
            "No single owner should show a materially worse pattern than "
            "the others.",
        ),
        _finding(
            "missing_source_data", False, "none",
            "Source should be populated across the dataset.",
        ),
        _finding(
            "duplicate_records", False, "none",
            "No duplicate deal_ids are expected.",
            duplicate_deal_ids=duplicate_ids,
        ),
        _finding(
            "invalid_dates", False, "none",
            "No expected_close_date should precede created_at.",
            count=invalid_count,
        ),
        _finding(
            "high_value_outliers", False, "none",
            "No extreme outlier deals are expected.",
        ),
        _finding(
            "win_rate_deterioration", False, "none",
            "Win rate should be stable between historical and recent "
            "closed deals.",
            historical_win_rate=hist_win_rate, recent_win_rate=recent_win_rate,
        ),
    ]

    return {
        "schema_version": SCHEMA_VERSION,
        "dataset": "demo-b2b-healthy.csv",
        "purpose": "evaluation-only; not read by the analysis pipeline",
        "company": config.COMPANY_NAME,
        "analysis_date": config.ANALYSIS_DATE.isoformat(),
        "note": (
            "The future Pipeline Doctor should NOT invent critical "
            "findings when analyzing this dataset."
        ),
        "findings": findings,
    }


def build_poor_data_truth(rows: list[dict]) -> dict:
    missing_source = checks.missing_field_fraction(rows, "source")
    missing_last_activity = checks.missing_field_fraction(rows, "last_activity_at")
    missing_stage_entered = checks.missing_field_fraction(rows, "stage_entered_at")
    depth_days = checks.history_depth_days(rows)

    findings = [
        _finding(
            "missing_source", True, "info",
            "A large share of rows have a missing source value.",
            fraction=missing_source, target_fraction=poor_data.MISSING_FRACTIONS["source"],
        ),
        _finding(
            "missing_last_activity_at", True, "info",
            "A large share of rows have a missing last_activity_at value.",
            fraction=missing_last_activity,
            target_fraction=poor_data.MISSING_FRACTIONS["last_activity_at"],
        ),
        _finding(
            "missing_stage_entered_at", True, "info",
            "A large share of rows have a missing stage_entered_at value.",
            fraction=missing_stage_entered,
            target_fraction=poor_data.MISSING_FRACTIONS["stage_entered_at"],
        ),
        _finding(
            "insufficient_history_depth", True, "info",
            "The dataset only spans a short window, too shallow to "
            "support a reliable recent-vs-historical trend comparison.",
            history_depth_days=depth_days,
            max_expected_depth_days=poor_data.HISTORY_DEPTH_DAYS,
        ),
    ]

    return {
        "schema_version": SCHEMA_VERSION,
        "dataset": "demo-b2b-poor-data.csv",
        "purpose": "evaluation-only; not read by the analysis pipeline",
        "company": config.COMPANY_NAME,
        "analysis_date": config.ANALYSIS_DATE.isoformat(),
        "note": (
            "Any future trend or health analysis over this dataset should "
            "report INSUFFICIENT_DATA rather than inventing conclusions "
            "the data cannot support."
        ),
        "findings": findings,
    }
