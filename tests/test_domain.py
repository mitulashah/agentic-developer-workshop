from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from workshop_lab.domain import CargoBook, Contract, Nomination, TradingData, reconcile
from workshop_lab.models import SourceUnavailable, demo_principal


@pytest.mark.parametrize("quantity", [True, 100000.1, "0", "-1", "NaN", "Infinity", "1e100"])
def test_invalid_or_inexact_quantities_are_rejected(quantity):
    data = CargoBook.load().data.nominations[0].model_dump(mode="json")
    data["quantity"] = quantity
    with pytest.raises(ValidationError):
        Nomination.model_validate(data)


@pytest.mark.parametrize("tolerance", [True, 2.1, "-1", "101"])
def test_invalid_contract_tolerance_is_rejected(tolerance):
    data = CargoBook.load().data.contracts[0].model_dump(mode="json")
    data["tolerance_pct"] = tolerance
    with pytest.raises(ValidationError):
        Contract.model_validate(data)


def test_reversed_or_missing_contract_dates_are_not_defaulted():
    data = CargoBook.load().data.contracts[0].model_dump(mode="json")
    data["window_start"] = "2027-01-17"
    with pytest.raises(ValidationError, match="ordered"):
        Contract.model_validate(data)
    del data["window_start"]
    with pytest.raises(ValidationError):
        Contract.model_validate(data)


def test_duplicate_cargo_or_deal_ids_are_rejected():
    data = CargoBook.load().data.model_dump(mode="json")
    data["nominations"].append(data["nominations"][0])
    with pytest.raises(ValidationError, match="unique"):
        TradingData.model_validate(data)


def test_zero_tolerance_and_fractional_barrels_use_exact_decimal_arithmetic():
    book = CargoBook.load()
    nomination = book.nomination("CARGO-1002", demo_principal("trader"))
    contract = book.contract(nomination.contract_id, demo_principal("trader")).model_copy(
        update={
            "quantity": Decimal("100000.000001"),
            "tolerance_pct": Decimal("0"),
        }
    )
    exact = nomination.model_copy(update={"quantity": Decimal("100000.000001")})
    assert not reconcile(contract, exact).findings
    assert {item.code for item in reconcile(contract, nomination).findings} == {
        "QUANTITY_BELOW_TOLERANCE"
    }


def test_wrong_linked_contract_or_desk_is_not_reconciled():
    book = CargoBook.load()
    nomination = book.nomination("CARGO-1002", demo_principal("trader"))
    contract = book.contract("DEAL-1001", demo_principal("trader"))
    with pytest.raises(SourceUnavailable):
        reconcile(contract, nomination)
    correct = book.contract("DEAL-1002", demo_principal("trader"))
    with pytest.raises(SourceUnavailable):
        reconcile(correct, nomination.model_copy(update={"desk": "products"}))


def test_only_the_implemented_checks_can_claim_a_cargo_is_within_terms():
    book = CargoBook.load()
    result = book.assess("CARGO-1005", demo_principal("trader"))
    assert not result.findings
    nomination = book.nomination("CARGO-1005", demo_principal("trader"))
    contract = book.contract(nomination.contract_id, demo_principal("trader"))
    assert nomination.load_terminal != contract.load_terminal
    assert "load_terminal" not in result.checked_dimensions


def test_source_hash_changes_with_input_or_check_version(monkeypatch):
    import workshop_lab.domain as domain

    book = CargoBook.load()
    nomination = book.nomination("CARGO-1002", demo_principal("trader"))
    contract = book.contract(nomination.contract_id, demo_principal("trader"))
    first = reconcile(contract, nomination)
    changed = reconcile(contract, nomination.model_copy(update={"loading_date": date(2027, 1, 16)}))
    assert first.source_hash != changed.source_hash
    monkeypatch.setattr(domain, "CHECK_VERSION", "cargo-review-test-version")
    assert reconcile(contract, nomination).source_hash != first.source_hash
