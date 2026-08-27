"""Tests for BUILD 3 -- CSV Ingestion & Smart Mapping.

Numbered test groups below correspond to the BUILD 3 spec's minimum test
list (PART 3/3). Items 22-24 ("BUILD 0/1/2 tests continue passing") are not
test functions here -- they're satisfied by running the full suite
(`test_smoke.py`, `test_generate_demo_data.py`, `test_crdm_models.py`, and
this file) together.
"""

from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from revops_core.ingestion import CSVIngestor
from revops_core.mapping import (
    ConfirmedMapping,
    MappingConfidence,
    MappingSuggester,
    build_coverage_report,
    confirm_mapping,
)
from revops_core.models import P0_FIELDS, P1_FIELDS, P2_FIELDS, Deal, RevenueDataset
from revops_core.normalization import (
    FieldNormalizer,
    NormalizationConfig,
    NormalizationError,
    detect_probability_scale,
    normalize_amount,
    normalize_date,
    normalize_probability,
    normalize_status,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASETS_DIR = REPO_ROOT / "examples" / "datasets"

CANONICAL_HEADERS = (*sorted(P0_FIELDS), *sorted(P1_FIELDS), *sorted(P2_FIELDS))


def _write_csv(path: Path, headers: list[str], rows: list[dict[str, str]]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=headers)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return path


# ---------------------------------------------------------------------
# 1. Canonical CSV exact mapping
# ---------------------------------------------------------------------


def test_canonical_headers_map_at_exact_confidence():
    result = MappingSuggester().suggest(list(CANONICAL_HEADERS))
    for suggestion in result.suggestions:
        assert suggestion.source_column == suggestion.canonical_field
        assert suggestion.confidence is MappingConfidence.EXACT
    assert result.unmapped_source_columns == ()
    assert result.ambiguous_fields() == ()


# ---------------------------------------------------------------------
# 2. Common English aliases
# ---------------------------------------------------------------------


def test_english_aliases_map_at_high_confidence():
    headers = ["Opportunity ID", "Deal Value", "Close Date", "Deal Owner"]
    result = MappingSuggester().suggest(headers)
    by_field = result.by_field()
    assert by_field["deal_id"].source_column == "Opportunity ID"
    assert by_field["amount"].source_column == "Deal Value"
    assert by_field["expected_close_date"].source_column == "Close Date"
    assert by_field["owner"].source_column == "Deal Owner"
    for field in ("deal_id", "amount", "expected_close_date", "owner"):
        assert by_field[field].confidence is MappingConfidence.HIGH


# ---------------------------------------------------------------------
# 3. Selected Portuguese aliases
# ---------------------------------------------------------------------


def test_portuguese_aliases_map_at_high_confidence():
    headers = ["valor", "responsavel", "etapa", "origem", "data_criacao"]
    result = MappingSuggester().suggest(headers)
    by_field = result.by_field()
    assert by_field["amount"].source_column == "valor"
    assert by_field["owner"].source_column == "responsavel"
    assert by_field["stage"].source_column == "etapa"
    assert by_field["source"].source_column == "origem"
    assert by_field["created_at"].source_column == "data_criacao"
    for field in ("amount", "owner", "stage", "source", "created_at"):
        assert by_field[field].confidence is MappingConfidence.HIGH


# ---------------------------------------------------------------------
# 4. Unknown column remains unmapped
# ---------------------------------------------------------------------


def test_unknown_column_remains_unmapped():
    result = MappingSuggester().suggest(["deal_id", "amount", "Favorite Color"])
    assert "Favorite Color" in result.unmapped_source_columns
    by_field = result.by_field()
    assert all(s.source_column != "Favorite Color" for s in by_field.values())


# ---------------------------------------------------------------------
# 5. Ambiguity is surfaced (both directions)
# ---------------------------------------------------------------------


def test_multiple_columns_for_one_field_is_ambiguous():
    """"Amount" and "Deal Value" both plausibly mean `amount`, at the same tier."""
    result = MappingSuggester().suggest(["deal_id", "Amount", "Deal Value", "status"])
    suggestion = result.by_field()["amount"]
    assert suggestion.source_column is None
    assert suggestion.confidence is MappingConfidence.UNMAPPED
    assert set(suggestion.alternative_columns) == {"Amount", "Deal Value"}
    assert "amount" in result.ambiguous_fields()


def test_one_column_for_multiple_fields_is_ambiguous():
    """"closing date" fuzzy-matches both expected_close_date and closed_at
    at the same (LOW) tier, with neither field's real header present to
    settle it first."""
    result = MappingSuggester().suggest(["deal_id", "stage", "amount", "status", "created_at", "closing date"])
    by_field = result.by_field()
    assert by_field["expected_close_date"].source_column is None
    assert by_field["closed_at"].source_column is None
    assert by_field["expected_close_date"].alternative_columns == ("closing date",)
    assert set(result.column_ambiguities["closing date"]) == {"expected_close_date", "closed_at"}


# ---------------------------------------------------------------------
# 6. Confirmed mapping overrides suggestion
# ---------------------------------------------------------------------


def test_confirmed_mapping_override_resolves_ambiguity():
    result = MappingSuggester().suggest(["deal_id", "Amount", "Deal Value", "status"])
    confirmed = confirm_mapping(result, overrides={"amount": "Deal Value"})
    assert confirmed.source_for("amount") == "Deal Value"


def test_confirmed_mapping_override_can_force_unmapped():
    result = MappingSuggester().suggest(list(CANONICAL_HEADERS))
    confirmed = confirm_mapping(result, overrides={"region": None})
    assert confirmed.source_for("region") is None
    assert confirmed.source_for("deal_id") == "deal_id"


def test_confirmed_mapping_override_rejects_unknown_column():
    result = MappingSuggester().suggest(["deal_id"])
    with pytest.raises(Exception):
        confirm_mapping(result, overrides={"amount": "Nonexistent Column"}, available_columns=["deal_id"])


# ---------------------------------------------------------------------
# 7. P0/P1/P2 coverage reporting
# ---------------------------------------------------------------------


def test_coverage_report_identifies_mapped_and_missing_fields_per_tier():
    mapping = ConfirmedMapping(canonical_to_source={f: f for f in P0_FIELDS} | {"owner": "owner"})
    report = build_coverage_report(mapping)
    assert set(report.mapped_p0) == P0_FIELDS
    assert report.missing_p0 == ()
    assert report.is_p0_complete
    assert "owner" in report.mapped_p1
    assert set(report.missing_p1) == (P1_FIELDS - {"owner"})
    assert set(report.missing_p2) == P2_FIELDS
    assert set(report.unavailable_for_analysis) == (P1_FIELDS - {"owner"}) | P2_FIELDS


def test_coverage_report_missing_p0_when_no_fields_mapped():
    report = build_coverage_report(ConfirmedMapping())
    assert set(report.missing_p0) == P0_FIELDS
    assert not report.is_p0_complete


# ---------------------------------------------------------------------
# 8. Whitespace / empty normalization
# ---------------------------------------------------------------------


def test_field_normalizer_treats_blank_as_none_for_every_field():
    normalizer = FieldNormalizer(NormalizationConfig())
    for field in ("status", "amount", "created_at", "probability", "activity_count", "owner"):
        assert normalizer.normalize(field, "") is None
        assert normalizer.normalize(field, "   ") is None
        assert normalizer.normalize(field, None) is None


def test_field_normalizer_passes_plain_text_through_for_deal_to_strip():
    normalizer = FieldNormalizer(NormalizationConfig())
    # FieldNormalizer's blank-check already strips (it must, to tell "  " from
    # real content); Deal would have stripped it anyway, so this loses nothing.
    assert normalizer.normalize("owner", "  Ana  ") == "Ana"
    # Deal itself strips/validates -- proven end to end via Deal construction:
    assert Deal(
        deal_id="NC-1",
        stage="Qualification",
        amount="100",
        status="OPEN",
        created_at="2026-01-01",
        expected_close_date="2026-02-01",
        owner="  Ana  ",
    ).owner == "Ana"


# ---------------------------------------------------------------------
# 9. Status normalization
# ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("open", "OPEN"),
        ("Opened", "OPEN"),
        ("won", "WON"),
        ("Closed Won", "WON"),
        ("closed_won", "WON"),
        ("lost", "LOST"),
        ("Closed Lost", "LOST"),
        ("closed_lost", "LOST"),
        ("ganho", "WON"),
        ("perdido", "LOST"),
    ],
)
def test_status_safe_variants_normalize(raw, expected):
    assert normalize_status(raw) == expected


def test_status_unsafe_value_is_rejected_not_guessed():
    with pytest.raises(NormalizationError):
        normalize_status("Contract Sent")


# ---------------------------------------------------------------------
# 10. ISO date normalization
# ---------------------------------------------------------------------


def test_iso_date_normalizes():
    assert normalize_date("2026-04-10", NormalizationConfig()) == date(2026, 4, 10)


# ---------------------------------------------------------------------
# 11. Ambiguous date is not silently guessed
# ---------------------------------------------------------------------


def test_ambiguous_date_format_rejected_by_default():
    with pytest.raises(NormalizationError):
        normalize_date("01/02/2026", NormalizationConfig())


def test_ambiguous_date_format_accepted_with_explicit_convention():
    config = NormalizationConfig(date_input_formats=("%d/%m/%Y",))
    assert normalize_date("01/02/2026", config) == date(2026, 2, 1)


# ---------------------------------------------------------------------
# 12. Amount normalization
# ---------------------------------------------------------------------


def test_plain_amount_normalizes():
    assert normalize_amount("47500", NormalizationConfig()) == Decimal("47500")
    assert normalize_amount("47500.50", NormalizationConfig()) == Decimal("47500.50")


def test_us_convention_amount_normalizes():
    config = NormalizationConfig(decimal_convention="us")
    assert normalize_amount("1,234.56", config) == Decimal("1234.56")


def test_br_convention_amount_normalizes():
    config = NormalizationConfig(decimal_convention="br")
    assert normalize_amount("R$ 125.000,00", config) == Decimal("125000.00")


# ---------------------------------------------------------------------
# 13. Invalid amount handled safely
# ---------------------------------------------------------------------


def test_locale_formatted_amount_rejected_without_explicit_convention():
    with pytest.raises(NormalizationError):
        normalize_amount("R$ 125.000,00", NormalizationConfig())


def test_garbage_amount_rejected():
    with pytest.raises(NormalizationError):
        normalize_amount("not a number", NormalizationConfig())


# ---------------------------------------------------------------------
# 14. Probability normalization
# ---------------------------------------------------------------------


def test_probability_scale_detected_as_percent_when_any_value_exceeds_one():
    assert detect_probability_scale(["0", "10", "25", "100"]) == "percent"
    assert normalize_probability("60", "percent") == pytest.approx(0.60)


def test_probability_scale_detected_as_fraction_when_values_stay_within_bounds():
    assert detect_probability_scale(["0.1", "0.25", "0.6"]) == "fraction"
    assert normalize_probability("0.6", "fraction") == pytest.approx(0.6)


# ---------------------------------------------------------------------
# 15. Negative activity_count handled per CRDM rules
# ---------------------------------------------------------------------


def test_negative_activity_count_rejects_the_row_not_silently_fixed(tmp_path):
    headers = ["deal_id", "stage", "amount", "status", "created_at", "expected_close_date", "activity_count"]
    _write_csv(
        tmp_path / "negative_count.csv",
        headers,
        [
            {
                "deal_id": "NC-1",
                "stage": "Qualification",
                "amount": "1000",
                "status": "OPEN",
                "created_at": "2026-01-01",
                "expected_close_date": "2026-02-01",
                "activity_count": "-1",
            }
        ],
    )
    result = CSVIngestor().ingest(tmp_path / "negative_count.csv")
    assert result.success
    assert result.accepted_row_count == 0
    assert result.rejected_row_count == 1
    assert result.dataset.record_count == 0
    assert any("CRDM validation failed" in issue.message for issue in result.errors)


# ---------------------------------------------------------------------
# 16. Malformed row reported without destroying the whole dataset
# ---------------------------------------------------------------------


def test_malformed_row_reported_but_other_rows_still_ingest(tmp_path):
    headers = ["deal_id", "stage", "amount", "status", "created_at", "expected_close_date"]
    rows = [
        {
            "deal_id": "NC-1",
            "stage": "Qualification",
            "amount": "1000",
            "status": "OPEN",
            "created_at": "2026-01-01",
            "expected_close_date": "2026-02-01",
        },
        {
            "deal_id": "NC-2",
            "stage": "Qualification",
            "amount": "2000",
            "status": "MAYBE",  # malformed
            "created_at": "2026-01-05",
            "expected_close_date": "2026-02-05",
        },
        {
            "deal_id": "NC-3",
            "stage": "Qualification",
            "amount": "3000",
            "status": "OPEN",
            "created_at": "2026-01-10",
            "expected_close_date": "2026-02-10",
        },
    ]
    _write_csv(tmp_path / "mixed.csv", headers, rows)
    result = CSVIngestor().ingest(tmp_path / "mixed.csv")
    assert result.success
    assert result.accepted_row_count == 2
    assert result.rejected_row_count == 1
    assert result.total_row_count == 3
    assert {d.deal_id for d in result.dataset.deals} == {"NC-1", "NC-3"}
    bad_row_issues = [i for i in result.errors if i.row_number == 2]
    assert bad_row_issues


# ---------------------------------------------------------------------
# 17. Missing P0 mapping produces appropriate failure
# ---------------------------------------------------------------------


def test_missing_p0_mapping_is_a_dataset_level_failure(tmp_path):
    headers = ["deal_id", "stage", "status", "created_at", "expected_close_date"]  # no amount column at all
    _write_csv(
        tmp_path / "no_amount.csv",
        headers,
        [
            {
                "deal_id": "NC-1",
                "stage": "Qualification",
                "status": "OPEN",
                "created_at": "2026-01-01",
                "expected_close_date": "2026-02-01",
            }
        ],
    )
    result = CSVIngestor().ingest(tmp_path / "no_amount.csv")
    assert not result.success
    assert result.dataset is None
    assert result.accepted_row_count == 0
    assert result.rejected_row_count == 0
    assert "amount" in result.dataset_level_error


def test_duplicate_headers_is_a_dataset_level_failure(tmp_path):
    path = tmp_path / "dup_headers.csv"
    path.write_text("deal_id,amount,amount\nNC-1,100,200\n", encoding="utf-8")
    result = CSVIngestor().ingest(path)
    assert not result.success
    assert result.dataset is None
    assert "duplicate" in result.dataset_level_error.lower()


# ---------------------------------------------------------------------
# 18/19/20. Official demo datasets ingest through production ingestion
# ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "csv_name",
    ["demo-b2b-healthy.csv", "demo-b2b-problematic.csv", "demo-b2b-poor-data.csv"],
)
def test_demo_datasets_ingest_successfully(csv_name):
    result = CSVIngestor().ingest(DATASETS_DIR / csv_name)
    assert result.success
    assert result.dataset_level_error is None
    assert result.coverage.is_p0_complete
    assert result.dataset.record_count == result.accepted_row_count
    assert result.accepted_row_count + result.rejected_row_count == result.total_row_count


def test_healthy_dataset_ingests_every_row():
    result = CSVIngestor().ingest(DATASETS_DIR / "demo-b2b-healthy.csv")
    assert result.rejected_row_count == 0
    assert result.accepted_row_count == result.total_row_count


def test_problematic_dataset_ingests_every_row_including_structurally_valid_anomalies():
    """Duplicate deal_ids and expected_close_date < created_at are
    structurally valid CRDM data (BUILD 4's job to flag) -- BUILD 3 must
    not reject or silently clean them."""
    result = CSVIngestor().ingest(DATASETS_DIR / "demo-b2b-problematic.csv")
    assert result.rejected_row_count == 0
    assert result.accepted_row_count == result.total_row_count
    deal_ids = [d.deal_id for d in result.dataset.deals]
    assert len(deal_ids) != len(set(deal_ids))  # the 3 planted duplicates survive
    assert any(d.expected_close_date < d.created_at for d in result.dataset.deals)


def test_poor_data_dataset_ingests_to_maximum_structurally_valid_extent():
    result = CSVIngestor().ingest(DATASETS_DIR / "demo-b2b-poor-data.csv")
    assert result.rejected_row_count == 0
    assert result.accepted_row_count == result.total_row_count
    # Deliberate missingness (source/last_activity_at/stage_entered_at) survives as None,
    # not invented -- same guarantee BUILD 2 already proved for these datasets.
    assert any(d.source is None for d in result.dataset.deals)
    assert any(d.last_activity_at is None for d in result.dataset.deals)
    assert any(d.stage_entered_at is None for d in result.dataset.deals)


# ---------------------------------------------------------------------
# 21. Ingestion produces RevenueDataset/CRDM objects
# ---------------------------------------------------------------------


def test_ingestion_result_dataset_is_a_revenue_dataset_of_deals():
    result = CSVIngestor().ingest(DATASETS_DIR / "demo-b2b-healthy.csv")
    assert isinstance(result.dataset, RevenueDataset)
    assert result.dataset.record_count > 0
    for deal in result.dataset.deals:
        assert isinstance(deal, Deal)
