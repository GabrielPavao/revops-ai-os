"""Tests for BUILD 1 -- the synthetic golden dataset generator.

These tests verify the generator itself (determinism, data-contract
compliance) and, separately, that the specific anomalies BUILD 1 was
asked to plant in the problematic dataset are actually present and
programmatically verifiable -- and that they are absent from the healthy
dataset, and that the poor-data dataset really is controlled-missing.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from scripts.generate_demo_data import checks, cli, config, poor_data

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASETS_DIR = REPO_ROOT / "examples" / "datasets"
TRUTH_DIR = REPO_ROOT / "examples" / "golden_truth"

SEED = 42


def _read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _read_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


# ---------------------------------------------------------------------
# 1. Generator runs successfully / 2. expected CSV files are generated
# ---------------------------------------------------------------------

def test_generator_runs_and_produces_files(tmp_path):
    datasets_dir = tmp_path / "datasets"
    truth_dir = tmp_path / "truth"
    cli.write_all(SEED, datasets_dir, truth_dir)

    for name in ("demo-b2b-healthy.csv", "demo-b2b-problematic.csv", "demo-b2b-poor-data.csv"):
        assert (datasets_dir / name).exists(), f"missing {name}"

    for name in ("problematic-truth.json", "healthy-truth.json", "poor-data-truth.json"):
        assert (truth_dir / name).exists(), f"missing {name}"


def test_official_datasets_are_committed_in_examples_dir():
    """The three official datasets and truth files must exist at the
    fixed repo paths, not only be reproducible on demand."""
    for name in ("demo-b2b-healthy.csv", "demo-b2b-problematic.csv", "demo-b2b-poor-data.csv"):
        assert (DATASETS_DIR / name).exists(), f"missing official dataset {name}"
    for name in ("problematic-truth.json", "healthy-truth.json", "poor-data-truth.json"):
        assert (TRUTH_DIR / name).exists(), f"missing official golden truth {name}"


# ---------------------------------------------------------------------
# 3. Required columns exist / 4. statuses are valid
# ---------------------------------------------------------------------

@pytest.mark.parametrize(
    "filename",
    ["demo-b2b-healthy.csv", "demo-b2b-problematic.csv", "demo-b2b-poor-data.csv"],
)
def test_columns_and_statuses(filename):
    rows = _read_csv(DATASETS_DIR / filename)
    assert rows, f"{filename} has no rows"

    with (DATASETS_DIR / filename).open(newline="", encoding="utf-8") as fh:
        header = next(csv.reader(fh))
    assert header == config.CSV_COLUMNS

    for row in rows:
        assert row["status"] in config.VALID_STATUSES
        assert row["currency"] == "BRL"
        # amount must be plain numeric, never a formatted currency string
        assert row["amount"].replace("-", "").isdigit()


@pytest.mark.parametrize(
    "filename",
    ["demo-b2b-healthy.csv", "demo-b2b-problematic.csv", "demo-b2b-poor-data.csv"],
)
def test_dates_are_iso_format(filename):
    rows = _read_csv(DATASETS_DIR / filename)
    date_fields = ["created_at", "stage_entered_at", "expected_close_date", "closed_at", "last_activity_at"]
    for row in rows:
        for field in date_fields:
            value = row[field]
            if value == "":
                continue
            # Raises if not YYYY-MM-DD.
            import datetime

            datetime.date.fromisoformat(value)


# ---------------------------------------------------------------------
# 5. Same seed produces deterministic output
# ---------------------------------------------------------------------

def test_same_seed_is_deterministic(tmp_path):
    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    cli.write_all(SEED, dir_a / "datasets", dir_a / "truth")
    cli.write_all(SEED, dir_b / "datasets", dir_b / "truth")

    for name in ("demo-b2b-healthy.csv", "demo-b2b-problematic.csv", "demo-b2b-poor-data.csv"):
        content_a = (dir_a / "datasets" / name).read_bytes()
        content_b = (dir_b / "datasets" / name).read_bytes()
        assert content_a == content_b, f"{name} differs between two runs with the same seed"

    for name in ("problematic-truth.json", "healthy-truth.json", "poor-data-truth.json"):
        content_a = (dir_a / "truth" / name).read_bytes()
        content_b = (dir_b / "truth" / name).read_bytes()
        assert content_a == content_b, f"{name} differs between two runs with the same seed"


def test_different_seed_changes_output(tmp_path):
    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    cli.write_all(42, dir_a / "datasets", dir_a / "truth")
    cli.write_all(7, dir_b / "datasets", dir_b / "truth")

    content_a = (dir_a / "datasets" / "demo-b2b-problematic.csv").read_bytes()
    content_b = (dir_b / "datasets" / "demo-b2b-problematic.csv").read_bytes()
    assert content_a != content_b


# ---------------------------------------------------------------------
# 6. Problematic golden truth exists and is valid
# ---------------------------------------------------------------------

EXPECTED_PROBLEMATIC_FINDING_IDS = {
    "proposal_bottleneck",
    "outbound_conversion_deterioration",
    "pipeline_concentration",
    "stale_deals",
    "unrealistic_close_dates",
    "sales_cycle_deterioration",
    "owner_bottleneck",
    "missing_source_data",
    "duplicate_records",
    "invalid_dates",
    "high_value_outliers",
    "win_rate_deterioration",
}


def test_problematic_golden_truth_schema():
    truth = _read_json(TRUTH_DIR / "problematic-truth.json")
    assert truth["dataset"] == "demo-b2b-problematic.csv"
    findings = truth["findings"]
    assert len(findings) == 12

    ids = {f["id"] for f in findings}
    assert ids == EXPECTED_PROBLEMATIC_FINDING_IDS

    for finding in findings:
        for key in ("id", "expected", "severity", "description"):
            assert key in finding, f"finding {finding.get('id')} missing '{key}'"
        assert finding["expected"] is True


# ---------------------------------------------------------------------
# 7. Key planted anomalies can be verified programmatically
# ---------------------------------------------------------------------

@pytest.fixture(scope="module")
def problematic_rows():
    return _read_csv(DATASETS_DIR / "demo-b2b-problematic.csv")


def test_planted_proposal_bottleneck(problematic_rows):
    hist_avg, recent_avg = checks.proposal_dwell_by_cohort(problematic_rows)
    assert hist_avg is not None and recent_avg is not None
    assert recent_avg >= 1.5 * hist_avg


def test_planted_outbound_conversion_deterioration(problematic_rows):
    hist_rate, recent_rate = checks.win_rate_by_recency(problematic_rows, source="Outbound")
    assert hist_rate is not None and recent_rate is not None
    assert recent_rate <= 0.5 * hist_rate


def test_planted_pipeline_concentration(problematic_rows):
    ratio = checks.top5_open_concentration(problematic_rows)
    assert 0.35 <= ratio <= 0.45


def test_planted_stale_deals(problematic_rows):
    assert checks.stale_deal_count(problematic_rows) >= 15


def test_planted_unrealistic_close_dates(problematic_rows):
    assert checks.unrealistic_close_date_count(problematic_rows) >= 8


def test_planted_sales_cycle_deterioration(problematic_rows):
    hist_avg, recent_avg = checks.sales_cycle_by_recency(problematic_rows)
    assert hist_avg is not None and recent_avg is not None
    assert recent_avg >= 1.4 * hist_avg


def test_planted_owner_bottleneck(problematic_rows):
    win_rates = checks.owner_win_rates(problematic_rows)
    stale_share = checks.owner_stale_share(problematic_rows)
    diego_rate = win_rates["Diego"]
    other_rates = [v for owner, v in win_rates.items() if owner != "Diego" and v is not None]
    assert diego_rate is not None
    assert diego_rate == min(v for v in win_rates.values() if v is not None)
    assert diego_rate <= min(other_rates) - 0.10
    assert stale_share["Diego"] == max(stale_share.values())
    assert stale_share["Diego"] >= 2 * sorted(stale_share.values())[-2]


def test_planted_missing_source_data(problematic_rows):
    fraction = checks.missing_source_fraction_recent(problematic_rows)
    assert 0.10 <= fraction <= 0.26


def test_planted_duplicate_records(problematic_rows):
    duplicates = checks.duplicate_deal_ids(problematic_rows)
    assert 1 <= len(duplicates) <= 10


def test_planted_invalid_dates(problematic_rows):
    assert 1 <= checks.invalid_date_count(problematic_rows) <= 10


def test_planted_high_value_outliers(problematic_rows):
    assert checks.high_value_outlier_count(problematic_rows) >= 2


def test_planted_win_rate_deterioration(problematic_rows):
    hist_rate, recent_rate = checks.win_rate_by_recency(problematic_rows)
    assert hist_rate is not None and recent_rate is not None
    assert recent_rate <= hist_rate - 0.10


# ---------------------------------------------------------------------
# 8. Healthy dataset does not accidentally contain the same
#    critical/problematic patterns
# ---------------------------------------------------------------------

@pytest.fixture(scope="module")
def healthy_rows():
    return _read_csv(DATASETS_DIR / "demo-b2b-healthy.csv")


def test_healthy_has_no_proposal_bottleneck(healthy_rows):
    hist_avg, recent_avg = checks.proposal_dwell_by_cohort(healthy_rows)
    assert hist_avg is not None and recent_avg is not None
    assert recent_avg < 1.5 * hist_avg


def test_healthy_has_no_outbound_conversion_collapse(healthy_rows):
    hist_rate, recent_rate = checks.win_rate_by_recency(healthy_rows, source="Outbound")
    assert hist_rate is not None and recent_rate is not None
    assert recent_rate > 0.5 * hist_rate


def test_healthy_has_no_extreme_concentration(healthy_rows):
    assert checks.top5_open_concentration(healthy_rows) < 0.35


def test_healthy_has_no_meaningful_stale_cluster(healthy_rows):
    assert checks.stale_deal_count(healthy_rows) <= 5


def test_healthy_has_no_unrealistic_close_dates(healthy_rows):
    assert checks.unrealistic_close_date_count(healthy_rows) <= 2


def test_healthy_has_no_sales_cycle_deterioration(healthy_rows):
    hist_avg, recent_avg = checks.sales_cycle_by_recency(healthy_rows)
    assert hist_avg is not None and recent_avg is not None
    assert recent_avg < 1.4 * hist_avg


def test_healthy_has_no_owner_bottleneck(healthy_rows):
    win_rates = [v for v in checks.owner_win_rates(healthy_rows).values() if v is not None]
    assert max(win_rates) - min(win_rates) < 0.20
    stale_shares = checks.owner_stale_share(healthy_rows).values()
    assert max(stale_shares) < 0.40


def test_healthy_has_no_duplicates_or_invalid_dates(healthy_rows):
    assert checks.duplicate_deal_ids(healthy_rows) == []
    assert checks.invalid_date_count(healthy_rows) == 0


def test_healthy_has_no_extreme_outliers(healthy_rows):
    assert checks.high_value_outlier_count(healthy_rows) == 0


def test_healthy_win_rate_is_stable(healthy_rows):
    hist_rate, recent_rate = checks.win_rate_by_recency(healthy_rows)
    assert hist_rate is not None and recent_rate is not None
    assert abs(hist_rate - recent_rate) < 0.10


def test_healthy_truth_marks_everything_absent():
    truth = _read_json(TRUTH_DIR / "healthy-truth.json")
    assert len(truth["findings"]) == 12
    for finding in truth["findings"]:
        assert finding["expected"] is False


# ---------------------------------------------------------------------
# 9. Poor-data dataset actually contains controlled missingness
# ---------------------------------------------------------------------

@pytest.fixture(scope="module")
def poor_data_rows():
    return _read_csv(DATASETS_DIR / "demo-b2b-poor-data.csv")


def test_poor_data_has_controlled_missingness(poor_data_rows):
    assert checks.missing_field_fraction(poor_data_rows, "source") >= 0.25
    assert checks.missing_field_fraction(poor_data_rows, "last_activity_at") >= 0.20
    assert checks.missing_field_fraction(poor_data_rows, "stage_entered_at") >= 0.15


def test_poor_data_has_shallow_history(poor_data_rows):
    assert checks.history_depth_days(poor_data_rows) <= poor_data.HISTORY_DEPTH_DAYS + 5


def test_poor_data_truth_documents_insufficiency():
    truth = _read_json(TRUTH_DIR / "poor-data-truth.json")
    assert "INSUFFICIENT_DATA" in truth["note"]
    ids = {f["id"] for f in truth["findings"]}
    assert {"missing_source", "missing_last_activity_at", "missing_stage_entered_at", "insufficient_history_depth"} <= ids
