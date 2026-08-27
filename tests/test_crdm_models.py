"""Tests for BUILD 2 -- the Canonical Revenue Data Model (CRDM).

Numbered test groups below correspond to the BUILD 2 spec's minimum test
list. Item 17 ("BUILD 0 and BUILD 1 tests continue passing") is not a test
function here -- it's satisfied by running the full suite
(`test_smoke.py`, `test_generate_demo_data.py`, and this file) together.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from revops_core.models import (
    CRDM_SCHEMA_VERSION,
    P0_FIELDS,
    P1_FIELDS,
    P2_FIELDS,
    Deal,
    DealStatus,
    DatasetMetadata,
    RevenueDataset,
)

from support import dataset_from_csv, deal_from_csv_row

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASETS_DIR = REPO_ROOT / "examples" / "datasets"

P0_KWARGS = dict(
    deal_id="NC-00001",
    stage="Qualification",
    amount="47500",
    status="OPEN",
    created_at="2026-04-10",
    expected_close_date="2026-06-24",
)


def _full_deal_kwargs() -> dict:
    return {
        **P0_KWARGS,
        "deal_name": "Palmares Saude S.A. - Northstar Payments",
        "account_id": "ACC-00049",
        "account_name": "Palmares Saude S.A.",
        "currency": "BRL",
        "owner": "Ana",
        "stage_entered_at": "2026-06-27",
        "closed_at": None,
        "last_activity_at": "2026-06-14",
        "source": "Organic",
        "channel": "Organic Search",
        "campaign": "NC-Retarget-2025",
        "segment": "SMB",
        "industry": "Energia",
        "product": "Northstar Payments",
        "pipeline": "New Business",
        "probability": 0.10,
        "loss_reason": None,
        "activity_count": 2,
        "region": "Sudeste",
    }


# ---------------------------------------------------------------------
# 1. Valid canonical Deal creation
# ---------------------------------------------------------------------


def test_valid_deal_creation_with_all_fields():
    deal = Deal(**_full_deal_kwargs())
    assert deal.deal_id == "NC-00001"
    assert deal.status is DealStatus.OPEN
    assert deal.amount == Decimal("47500")
    assert deal.currency == "BRL"
    assert deal.probability == pytest.approx(0.10)


# ---------------------------------------------------------------------
# 2. Required P0 structural fields
# ---------------------------------------------------------------------


@pytest.mark.parametrize("missing_field", sorted(P0_FIELDS))
def test_missing_p0_field_rejected(missing_field):
    kwargs = dict(P0_KWARGS)
    del kwargs[missing_field]
    with pytest.raises(ValidationError):
        Deal(**kwargs)


def test_p0_fields_are_exactly_the_documented_set():
    assert P0_FIELDS == {
        "deal_id",
        "stage",
        "amount",
        "status",
        "created_at",
        "expected_close_date",
    }


# ---------------------------------------------------------------------
# 3. Optional P1/P2 fields may be absent
# ---------------------------------------------------------------------


def test_deal_constructible_from_p0_fields_only():
    deal = Deal(**P0_KWARGS)
    for field_name in P1_FIELDS | P2_FIELDS:
        assert getattr(deal, field_name) is None, f"{field_name} should default to None"


def test_field_tiers_partition_all_deal_fields_exactly():
    all_fields = set(Deal.model_fields.keys())
    assert P0_FIELDS | P1_FIELDS | P2_FIELDS == all_fields
    assert not (P0_FIELDS & P1_FIELDS)
    assert not (P0_FIELDS & P2_FIELDS)
    assert not (P1_FIELDS & P2_FIELDS)


# ---------------------------------------------------------------------
# 4/5. DealStatus values
# ---------------------------------------------------------------------


@pytest.mark.parametrize("status", ["OPEN", "WON", "LOST"])
def test_valid_deal_status_accepted(status):
    deal = Deal(**{**P0_KWARGS, "status": status})
    assert deal.status.value == status


def test_invalid_deal_status_rejected():
    with pytest.raises(ValidationError):
        Deal(**{**P0_KWARGS, "status": "MAYBE"})


# ---------------------------------------------------------------------
# 6. Monetary amount handling
# ---------------------------------------------------------------------


def test_amount_is_decimal_not_float():
    deal = Deal(**{**P0_KWARGS, "amount": "10000.01"})
    assert isinstance(deal.amount, Decimal)
    assert deal.amount == Decimal("10000.01")


def test_amount_decimal_avoids_binary_float_rounding_error():
    # This exact sum is not representable exactly in binary floating point
    # (0.1 + 0.2 != 0.3 with `float`); Decimal is exact here, which is the
    # documented reason the CRDM uses Decimal for money.
    assert Decimal("0.10") + Decimal("0.20") == Decimal("0.30")


def test_amount_accepts_numeric_string_and_int():
    assert Deal(**{**P0_KWARGS, "amount": 47500}).amount == Decimal("47500")
    assert Deal(**{**P0_KWARGS, "amount": "47500"}).amount == Decimal("47500")


# ---------------------------------------------------------------------
# 7. Probability boundary validation
# ---------------------------------------------------------------------


@pytest.mark.parametrize("value", [0.0, 0.5, 1.0])
def test_probability_within_0_1_accepted(value):
    deal = Deal(**{**P0_KWARGS, "probability": value})
    assert deal.probability == value


@pytest.mark.parametrize("value", [-0.01, 1.01, 100])
def test_probability_outside_0_1_rejected(value):
    with pytest.raises(ValidationError):
        Deal(**{**P0_KWARGS, "probability": value})


def test_probability_absent_by_default():
    assert Deal(**P0_KWARGS).probability is None


# ---------------------------------------------------------------------
# 8. Negative activity_count rejected
# ---------------------------------------------------------------------


def test_negative_activity_count_rejected():
    with pytest.raises(ValidationError):
        Deal(**{**P0_KWARGS, "activity_count": -1})


def test_zero_activity_count_accepted():
    assert Deal(**{**P0_KWARGS, "activity_count": 0}).activity_count == 0


# ---------------------------------------------------------------------
# 9. String identifiers supported
# ---------------------------------------------------------------------


@pytest.mark.parametrize("deal_id", ["NC-00001", "a1b2c3", "SF-Opportunity-00042Z"])
def test_non_numeric_string_deal_id_supported(deal_id):
    deal = Deal(**{**P0_KWARGS, "deal_id": deal_id})
    assert deal.deal_id == deal_id
    assert isinstance(deal.deal_id, str)


def test_empty_deal_id_rejected():
    with pytest.raises(ValidationError):
        Deal(**{**P0_KWARGS, "deal_id": ""})


# ---------------------------------------------------------------------
# 10. Canonical date parsing/representation
# ---------------------------------------------------------------------


def test_iso_date_strings_parsed_into_date_objects():
    deal = Deal(**P0_KWARGS)
    assert deal.created_at == date(2026, 4, 10)
    assert isinstance(deal.created_at, date)


def test_date_object_input_also_accepted():
    deal = Deal(**{**P0_KWARGS, "created_at": date(2026, 4, 10)})
    assert deal.created_at == date(2026, 4, 10)


def test_malformed_date_string_rejected():
    with pytest.raises(ValidationError):
        Deal(**{**P0_KWARGS, "created_at": "10/04/2026"})


# ---------------------------------------------------------------------
# 11. Messy-but-representable business data survives structural parsing
# ---------------------------------------------------------------------


def test_expected_close_date_before_created_at_is_structurally_valid():
    """A business/data-quality problem (BUILD 4's job), not a structural one."""
    deal = Deal(
        **{
            **P0_KWARGS,
            "created_at": "2026-06-01",
            "expected_close_date": "2026-01-01",
        }
    )
    assert deal.expected_close_date < deal.created_at


def test_blank_optional_fields_become_none_not_empty_string():
    deal = Deal(**{**P0_KWARGS, "source": "", "owner": "   "})
    assert deal.source is None
    assert deal.owner is None


def test_unknown_currency_code_shape_rejected_but_any_iso_looking_code_accepted():
    assert Deal(**{**P0_KWARGS, "currency": "jpy"}).currency == "JPY"
    with pytest.raises(ValidationError):
        Deal(**{**P0_KWARGS, "currency": "12A"})


# ---------------------------------------------------------------------
# 12. RevenueDataset creation
# ---------------------------------------------------------------------


def test_empty_revenue_dataset():
    dataset = RevenueDataset()
    assert dataset.deals == []
    assert dataset.record_count == 0
    assert isinstance(dataset.metadata, DatasetMetadata)


def test_revenue_dataset_with_deals():
    deals = [Deal(**P0_KWARGS), Deal(**{**P0_KWARGS, "deal_id": "NC-00002"})]
    dataset = RevenueDataset(deals=deals)
    assert dataset.record_count == 2
    assert dataset.deals[0].deal_id == "NC-00001"


# ---------------------------------------------------------------------
# 13. Metadata / schema version
# ---------------------------------------------------------------------


def test_schema_version_defaults_to_1_0():
    assert CRDM_SCHEMA_VERSION == "1.0"
    assert DatasetMetadata().schema_version == "1.0"


def test_dataset_metadata_fields_optional_except_schema_version():
    metadata = DatasetMetadata()
    assert metadata.dataset_id is None
    assert metadata.source_type is None
    assert metadata.reference_date is None
    assert metadata.schema_version == CRDM_SCHEMA_VERSION


def test_record_count_is_derived_not_trusted_from_metadata():
    # metadata.record_count is descriptive only; a stale/wrong value there
    # must not override the authoritative count derived from `deals`.
    deals = [Deal(**P0_KWARGS)]
    dataset = RevenueDataset(deals=deals, metadata=DatasetMetadata(record_count=999))
    assert dataset.record_count == 1


# ---------------------------------------------------------------------
# 14. Serialization
# ---------------------------------------------------------------------


def test_deal_serialization_is_json_safe():
    deal = Deal(**_full_deal_kwargs())
    dumped = deal.model_dump(mode="json")
    # Must be plain JSON-compatible types: json.dumps must not need a
    # custom encoder for Decimal/date/Enum.
    encoded = json.dumps(dumped)
    assert isinstance(json.loads(encoded), dict)
    assert dumped["amount"] == "47500"
    assert dumped["created_at"] == "2026-04-10"
    assert dumped["status"] == "OPEN"


def test_revenue_dataset_serialization_is_json_safe():
    dataset = RevenueDataset(deals=[Deal(**_full_deal_kwargs())])
    encoded = json.dumps(dataset.model_dump(mode="json"))
    assert isinstance(json.loads(encoded), dict)


# ---------------------------------------------------------------------
# 15. Serialization round-trip
# ---------------------------------------------------------------------


def test_deal_round_trip_via_json_dump():
    original = Deal(**_full_deal_kwargs())
    restored = Deal.model_validate(original.model_dump(mode="json"))
    assert restored == original


def test_revenue_dataset_round_trip_via_json_dump():
    original = RevenueDataset(
        deals=[Deal(**_full_deal_kwargs()), Deal(**P0_KWARGS)],
        metadata=DatasetMetadata(dataset_id="ds-1", default_currency="BRL"),
    )
    restored = RevenueDataset.model_validate(
        json.loads(json.dumps(original.model_dump(mode="json")))
    )
    assert restored == original


# ---------------------------------------------------------------------
# 16. BUILD 1 generated datasets -> CRDM via a test-only helper
# ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "csv_name",
    ["demo-b2b-healthy.csv", "demo-b2b-poor-data.csv", "demo-b2b-problematic.csv"],
)
def test_build1_dataset_converts_to_revenue_dataset(csv_name):
    dataset = dataset_from_csv(DATASETS_DIR / csv_name)
    assert dataset.record_count > 0
    for deal in dataset.deals:
        assert isinstance(deal, Deal)
        assert deal.status in (DealStatus.OPEN, DealStatus.WON, DealStatus.LOST)
        assert deal.amount >= 0
    # Serialization must survive real (not hand-built) data too.
    json.dumps(dataset.model_dump(mode="json"))


def test_build1_poor_data_missing_fields_survive_as_none():
    """demo-b2b-poor-data.csv has deliberate missingness in P1/P2 fields;
    the CRDM must represent that as None, not invent a value."""
    dataset = dataset_from_csv(DATASETS_DIR / "demo-b2b-poor-data.csv")
    assert any(deal.source is None for deal in dataset.deals)
    assert any(deal.stage_entered_at is None for deal in dataset.deals)
    assert any(deal.probability is None for deal in dataset.deals)


def test_build1_probability_scale_converted_from_percent_to_fraction():
    row = {
        "deal_id": "NC-TEST",
        "stage": "Qualification",
        "amount": "1000",
        "status": "OPEN",
        "created_at": "2026-01-01",
        "expected_close_date": "2026-02-01",
        "probability": "60",
    }
    deal = deal_from_csv_row(row)
    assert deal.probability == pytest.approx(0.60)
