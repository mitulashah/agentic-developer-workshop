import hashlib
import json
from datetime import date
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .models import (
    CHECK_VERSION,
    CHECKED_DIMENSIONS,
    AccessDenied,
    Assessment,
    Document,
    Finding,
    Principal,
    SourceUnavailable,
    ToolTimeout,
)


class CargoTerms(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    desk: Literal["crude", "products"]
    grade: str = Field(min_length=1, max_length=100)
    quantity: Decimal = Field(gt=0, le=Decimal("1000000000000"), max_digits=18, decimal_places=6)
    unit: Literal["bbl", "tonne"]
    load_terminal: str = Field(min_length=1, max_length=100)

    @field_validator("quantity", mode="before")
    @classmethod
    def exact_quantity(cls, value: object) -> object:
        if isinstance(value, (bool, float)):
            raise ValueError("Use an exact decimal string or integer for quantity.")
        return value


class Contract(CargoTerms):
    id: str = Field(pattern=r"^DEAL-[A-Z0-9-]+$")
    counterparty: str = Field(min_length=1, max_length=100)
    tolerance_pct: Decimal = Field(ge=0, le=100, max_digits=7, decimal_places=4)
    window_start: date
    window_end: date
    notes: str = Field(default="", max_length=1000)

    @field_validator("tolerance_pct", mode="before")
    @classmethod
    def exact_tolerance(cls, value: object) -> object:
        if isinstance(value, (bool, float)):
            raise ValueError("Use an exact decimal string or integer for tolerance_pct.")
        return value

    @model_validator(mode="after")
    def ordered_window(self) -> Self:
        if self.window_start > self.window_end:
            raise ValueError("The contract loading window must be ordered.")
        return self


class Nomination(CargoTerms):
    id: str = Field(pattern=r"^NOM-[A-Z0-9-]+$")
    cargo_id: str = Field(pattern=r"^CARGO-\d{4}$")
    contract_id: str = Field(pattern=r"^DEAL-[A-Z0-9-]+$")
    loading_date: date
    vessel: str = Field(min_length=1, max_length=100)
    notes: str = Field(default="", max_length=1000)


class TradingData(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    contracts: tuple[Contract, ...]
    nominations: tuple[Nomination, ...]

    @model_validator(mode="after")
    def unique_ids(self) -> Self:
        for values in (
            [item.id for item in self.contracts],
            [item.id for item in self.nominations],
            [item.cargo_id for item in self.nominations],
        ):
            if len(values) != len(set(values)):
                raise ValueError("Contract, nomination and cargo identifiers must be unique.")
        return self


def reconcile(contract: Contract, nomination: Nomination) -> Assessment:
    if nomination.contract_id != contract.id or nomination.desk != contract.desk:
        raise SourceUnavailable("The nomination and contract do not belong to the same deal/desk.")
    sources = (nomination.id, contract.id)
    findings: list[Finding] = []
    quantity_range = None
    if nomination.unit != contract.unit:
        findings.append(
            Finding(
                "UNIT_MISMATCH",
                contract.unit,
                nomination.unit,
                "Quantity comparison was not performed. No density or unit conversion is assumed.",
                sources,
            )
        )
    else:
        tolerance = contract.tolerance_pct / Decimal("100")
        lower = contract.quantity * (Decimal("1") - tolerance)
        upper = contract.quantity * (Decimal("1") + tolerance)
        quantity_range = (format(lower, "f"), format(upper, "f"))
        if nomination.quantity < lower or nomination.quantity > upper:
            code = (
                "QUANTITY_BELOW_TOLERANCE"
                if nomination.quantity < lower
                else "QUANTITY_ABOVE_TOLERANCE"
            )
            findings.append(
                Finding(
                    code,
                    f"{quantity_range[0]}-{quantity_range[1]} {contract.unit}",
                    f"{nomination.quantity:f} {nomination.unit}",
                    "The nomination is outside this synthetic contract's "
                    "inclusive quantity tolerance.",
                    sources,
                )
            )
    if nomination.grade != contract.grade:
        findings.append(
            Finding(
                "GRADE_MISMATCH",
                contract.grade,
                nomination.grade,
                "The nominated grade differs from the contract; "
                "this is not an approved substitution.",
                sources,
            )
        )
    if not contract.window_start <= nomination.loading_date <= contract.window_end:
        findings.append(
            Finding(
                "LOADING_WINDOW_MISMATCH",
                f"{contract.window_start.isoformat()} through {contract.window_end.isoformat()}",
                nomination.loading_date.isoformat(),
                "The nominated loading date is outside the inclusive contract window.",
                sources,
            )
        )
    snapshot = json.dumps(
        {
            "contract": contract.model_dump(mode="json"),
            "nomination": nomination.model_dump(mode="json"),
            "check_version": CHECK_VERSION,
            "checked_dimensions": CHECKED_DIMENSIONS,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return Assessment(
        cargo_id=nomination.cargo_id,
        desk=nomination.desk,
        nomination_id=nomination.id,
        contract_id=contract.id,
        quantity_unit=contract.unit,
        allowed_quantity_range=quantity_range,
        loading_window=(contract.window_start.isoformat(), contract.window_end.isoformat()),
        findings=tuple(sorted(findings, key=lambda finding: finding.code)),
        sources=sources,
        source_hash=hashlib.sha256(snapshot.encode("utf-8")).hexdigest(),
        check_version=CHECK_VERSION,
        checked_dimensions=CHECKED_DIMENSIONS,
    )


class CargoBook:
    def __init__(self, data: TradingData) -> None:
        self.data = data
        self._contracts = {item.id: item for item in data.contracts}
        self._nominations = {item.cargo_id: item for item in data.nominations}

    @classmethod
    def load(cls, path: Path | None = None) -> "CargoBook":
        content = (
            path.read_text(encoding="utf-8")
            if path is not None
            else files("workshop_lab")
            .joinpath("data", "trading_book.json")
            .read_text(encoding="utf-8")
        )
        return cls(TradingData.model_validate_json(content))

    def nomination(self, cargo_id: str, principal: Principal) -> Nomination:
        value = self._nominations.get(cargo_id)
        if value is None or value.desk not in principal.roles:
            raise AccessDenied("Cargo not found or not available to this demo desk.")
        return value

    def contract(self, identifier: str, principal: Principal) -> Contract:
        value = self._contracts.get(identifier)
        if value is None or value.desk not in principal.roles:
            raise SourceUnavailable("Contract not found or not available to this demo desk.")
        return value

    def assess(
        self, cargo_id: str, principal: Principal, *, simulate_timeout: bool = False
    ) -> Assessment:
        if simulate_timeout:
            raise ToolTimeout("Cargo reconciliation timed out; no exception case was recorded.")
        nomination = self.nomination(cargo_id, principal)
        contract = self.contract(nomination.contract_id, principal)
        return reconcile(contract, nomination)

    def source_documents(self) -> tuple[Document, ...]:
        records = (*self.data.contracts, *self.data.nominations)
        return tuple(
            Document(
                item.id,
                f"Synthetic {type(item).__name__.lower()} {item.id}",
                (),
                frozenset({item.desk}),
                json.dumps(item.model_dump(mode="json"), sort_keys=True),
                False,
            )
            for item in records
        )
