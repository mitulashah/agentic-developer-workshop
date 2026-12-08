from datetime import timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from workshop_lab.domain import PositionBook, TradingData, prepare_change, reconcile
from workshop_lab.models import AccessDenied, InvalidPlan, demo_principal

SCHEDULER = demo_principal("scheduler")


def test_position_accounts_for_all_purchased_gas_and_keeps_commodity_exposure():
    book = PositionBook.load()
    assessment = book.assess("POS-GAS-1001", SCHEDULER)
    option = assessment.alternatives[0]
    assert assessment.physical_imbalance == assessment.commodity_long == "15000"
    assert assessment.root_causes == ("DEMAND_FORECAST_CHANGED",)
    assert set(item.code for item in assessment.findings) == {
        "LONG_PHYSICAL_POSITION",
        "DELIVERY_NOMINATION_MISMATCH",
        "DEMAND_FORECAST_CHANGED",
    }
    assert option.eligible and option.payload.delivery_to == "67000"
    assert option.payload.storage_to == "15000"
    assert Decimal(option.payload.delivery_to) + Decimal(option.payload.storage_to) == Decimal(
        "82000"
    )
    assert option.payload.remaining_commodity_long == "15000"
    assert option.estimated_cost_usd == "1800.00"
    assert assessment.alternatives[2].estimated_cost_usd == "24000.00"
    assert all(not item.eligible and item.payload is None for item in assessment.alternatives[1:])
    assert len(assessment.sources) == 9


@pytest.mark.parametrize(
    "identifier,code",
    [
        ("POS-GAS-1003", "MISSING_CONFIRMATION"),
        ("POS-GAS-1004", "STORAGE_HEADROOM_INSUFFICIENT"),
    ],
)
def test_incomplete_or_constrained_evidence_produces_no_executable_option(identifier, code):
    result = PositionBook.load().assess(identifier, SCHEDULER)
    assert code in {item.code for item in result.findings}
    assert not any(item.eligible for item in result.alternatives)
    with pytest.raises(InvalidPlan):
        prepare_change(result)


def test_healthy_position_has_no_action_and_forecast_event_follows_old_nomination():
    book = PositionBook.load()
    result = book.assess("POS-GAS-1002", SCHEDULER)
    assert not result.findings and not result.alternatives and result.physical_imbalance == "0"
    with pytest.raises(InvalidPlan, match="already in place"):
        prepare_change(result)
    snapshot = book.position("POS-GAS-1001", SCHEDULER)
    assert (
        snapshot.nomination.observed_at < snapshot.forecast.observed_at < book.data.simulated_start
    )


@pytest.mark.parametrize(
    "quantity,eligible",
    [
        ("68000", True),
        ("68000.000001", False),
        ("66000", False),
        ("NaN", False),
        ("Infinity", False),
        ("-1", False),
    ],
)
def test_manual_modification_keeps_inclusive_tolerance_and_capacity(quantity, eligible):
    assessment = PositionBook.load().assess("POS-GAS-1001", SCHEDULER)
    if eligible:
        payload = prepare_change(assessment, Decimal(quantity))
        assert payload.storage_to == "14000"
        assert payload.residual_physical_imbalance == "1000"
        assert payload.estimated_cost_usd == "3280.00"
    else:
        with pytest.raises(InvalidPlan):
            prepare_change(assessment, Decimal(quantity))


@pytest.mark.parametrize("value", [True, 82000.0, "NaN", "Infinity", "-1", "0.0000001"])
def test_source_quantities_are_strict_exact_in_range_decimals(value):
    data = PositionBook.load().data.model_dump(mode="json")
    data["positions"][0]["etrm"]["trades"][0]["quantity"] = value
    with pytest.raises(ValidationError):
        TradingData.model_validate(data)


@pytest.mark.parametrize(
    "change,code",
    [
        ({"storage_route_open": False}, "STORAGE_ROUTE_RESTRICTED"),
        ({"storage_route_capacity": "14999.999999"}, "STORAGE_ROUTE_CAPACITY_INSUFFICIENT"),
    ],
)
def test_route_changes_never_get_silently_waived(change, code):
    book = PositionBook.load()
    data = book.data.model_dump(mode="json")
    data["positions"][0]["capacity"].update(change)
    changed = PositionBook(TradingData.model_validate(data))
    result = changed.assess("POS-GAS-1001", SCHEDULER)
    assert code in {item.code for item in result.findings}
    assert not result.alternatives[0].eligible
    assert result.source_hash != book.assess("POS-GAS-1001", SCHEDULER).source_hash


def test_deadline_and_stale_evidence_are_independent_execution_blocks():
    book = PositionBook.load()
    snapshot = book.position("POS-GAS-1001", SCHEDULER)
    at_deadline = reconcile(snapshot, snapshot.nomination.deadline)
    assert "DEADLINE_PASSED" in at_deadline.blockers
    assert not at_deadline.alternatives[0].eligible
    stale = reconcile(snapshot, book.data.simulated_start + timedelta(minutes=21))
    assert "STALE_SOURCE" in stale.blockers and "DEADLINE_PASSED" not in stale.blockers
    assert not stale.alternatives[0].eligible
    future = reconcile(snapshot, book.data.simulated_start - timedelta(minutes=5))
    assert "FUTURE_SOURCE" in future.blockers


def test_conflicting_confirmation_and_unavailable_supply_block_the_action():
    data = PositionBook.load().data.model_dump(mode="json")
    data["positions"][0]["confirmation"]["confirmed_quantity"] = "81000"
    data["positions"][0]["availability"]["quantity"] = "80000"
    result = PositionBook(TradingData.model_validate(data)).assess("POS-GAS-1001", SCHEDULER)
    assert {"CONFIRMATION_MISMATCH", "SUPPLY_SHORTFALL"}.issubset(result.blockers)
    assert not result.alternatives[0].eligible


def test_a_new_constraint_is_detected_even_after_the_gas_is_fully_allocated():
    book = PositionBook.load()
    data = book.data.model_dump(mode="json")
    data["positions"][0]["nomination"].update(delivery_quantity="67000", storage_quantity="15000")
    data["positions"][0]["capacity"]["storage_route_capacity"] = "10000"
    result = PositionBook(TradingData.model_validate(data)).assess("POS-GAS-1001", SCHEDULER)
    assert result.physical_imbalance == "0"
    assert "TRANSPORT_CAPACITY_CONSTRAINT" in result.root_causes
    assert "STORAGE_ROUTE_CAPACITY_INSUFFICIENT" in {item.code for item in result.findings}
    assert not any(item.eligible for item in result.alternatives)


def test_snapshot_ids_and_desk_authorization_are_not_inferred():
    book = PositionBook.load()
    with pytest.raises(AccessDenied):
        book.position("POS-GAS-2001", SCHEDULER)
    data = book.data.model_dump(mode="json")
    data["positions"].append(data["positions"][0])
    with pytest.raises(ValidationError):
        TradingData.model_validate(data)
