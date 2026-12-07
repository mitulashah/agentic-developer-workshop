import hashlib
import json
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from .models import (
    CHECK_VERSION,
    AccessDenied,
    Alternative,
    Assessment,
    Document,
    Finding,
    InvalidPlan,
    NominationChange,
    PositionInputs,
    Principal,
    SourceUnavailable,
    ToolTimeout,
)

DecimalValue = Annotated[Decimal, Field(max_digits=18, decimal_places=6)]


def parse_delivery_quantity(text: str) -> Decimal:
    return TypeAdapter(DecimalValue).validate_python(text)


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("*", mode="before")
    @classmethod
    def exact_numbers(cls, value: object, info: ValidationInfo) -> object:
        annotation = cls.model_fields[info.field_name].annotation
        if annotation == Decimal and isinstance(value, (bool, float)):
            raise ValueError("Use exact decimal strings or integers, not floats or booleans.")
        if annotation == datetime and isinstance(value, (bool, int, float)):
            raise ValueError("Use an explicit timezone-aware operational timestamp.")
        return value

    @field_validator("*")
    @classmethod
    def valid_values(cls, value: object) -> object:
        if isinstance(value, Decimal) and (
            not value.is_finite() or value < 0 or value > Decimal("1000000000000")
        ):
            raise ValueError("Amounts must be finite, nonnegative and within the demo range.")
        if isinstance(value, datetime) and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("Operational timestamps require a timezone.")
        return value


class Source(Record):
    id: str = Field(min_length=1, max_length=80)
    version: str = Field(min_length=1, max_length=80)
    observed_at: datetime
    notes: str = Field(default="", max_length=1000)


class ExecutedTrade(Record):
    id: str = Field(min_length=1, max_length=80)
    side: Literal["buy", "sell"]
    quantity: DecimalValue = Field(gt=0)


class Etrm(Source):
    trades: tuple[ExecutedTrade, ...] = Field(max_length=100)


class Availability(Source):
    quantity: DecimalValue


class Forecast(Source):
    previous_demand: DecimalValue
    demand: DecimalValue
    plant_status: Literal["online", "outage"] = "online"


class Nomination(Source):
    delivery_point: str = Field(min_length=1, max_length=100)
    storage_point: str = Field(min_length=1, max_length=100)
    delivery_quantity: DecimalValue
    storage_quantity: DecimalValue
    deadline: datetime


class Capacity(Source):
    delivery_capacity: DecimalValue
    storage_route_capacity: DecimalValue
    storage_route_open: bool = Field(strict=True)


class Storage(Source):
    inventory: DecimalValue
    capacity: DecimalValue
    injection_limit: DecimalValue
    other_committed_injection: DecimalValue = Decimal("0")

    @model_validator(mode="after")
    def inventory_bounds(self) -> "Storage":
        if self.inventory > self.capacity:
            raise ValueError("Stored inventory cannot exceed physical capacity.")
        return self


class Confirmation(Source):
    status: Literal["confirmed", "pending", "missing"]
    confirmed_quantity: DecimalValue


class Market(Source):
    storage_fee: DecimalValue
    routing_fee: DecimalValue
    imbalance_penalty: DecimalValue
    indicative_bid: DecimalValue


class DeskPolicy(Source):
    tolerance: DecimalValue
    source_max_age_seconds: int = Field(ge=1, le=86400, strict=True)
    permits_nomination_change: bool = Field(default=True, strict=True)


class PositionSnapshot(Record):
    id: str = Field(pattern=r"^POS-GAS-\d{4}$")
    desk: Literal["gulf_gas", "north_gas"]
    gas_day: date
    unit: Literal["MMBtu"]
    etrm: Etrm
    availability: Availability
    forecast: Forecast
    nomination: Nomination
    capacity: Capacity
    storage: Storage
    confirmation: Confirmation
    market: Market
    policy: DeskPolicy

    def feeds(self) -> tuple[Source, ...]:
        return (
            self.etrm,
            self.availability,
            self.forecast,
            self.nomination,
            self.capacity,
            self.storage,
            self.confirmation,
            self.market,
            self.policy,
        )

    @model_validator(mode="after")
    def unique_source_ids(self) -> "PositionSnapshot":
        ids = [feed.id for feed in self.feeds()]
        trade_ids = [trade.id for trade in self.etrm.trades]
        if len(set(ids)) != len(ids) or len(set(trade_ids)) != len(trade_ids):
            raise ValueError("Source and executed trade IDs must be unique within a position.")
        return self


class TradingData(Record):
    simulated_start: datetime
    positions: tuple[PositionSnapshot, ...]

    @model_validator(mode="after")
    def unique_positions(self) -> "TradingData":
        if len({item.id for item in self.positions}) != len(self.positions):
            raise ValueError("Position IDs must be unique.")
        return self


def amount(value: Decimal) -> str:
    return format(value, "f")


def prepare_change(
    assessment: Assessment, delivery_quantity: Decimal | None = None
) -> NominationChange:
    if assessment.blockers:
        raise InvalidPlan("Submission blocked: " + ", ".join(assessment.blockers))
    values = assessment.inputs
    demand = Decimal(values.demand)
    delivery = demand if delivery_quantity is None else delivery_quantity
    if not delivery.is_finite() or delivery < 0:
        raise InvalidPlan("The delivery quantity must be a finite nonnegative exact decimal.")
    try:
        TypeAdapter(DecimalValue).validate_python(delivery)
    except ValidationError as error:
        raise InvalidPlan("Use at most six decimal places for a modified nomination.") from error
    supply = Decimal(values.net_supply)
    injection = supply - delivery
    residual = delivery - demand
    if abs(residual) > Decimal(values.tolerance):
        raise InvalidPlan("The modified delivery leaves the position outside the desk tolerance.")
    if (
        delivery > Decimal(values.delivery_capacity)
        or supply > Decimal(values.available_supply)
        or injection < 0
        or injection > Decimal(values.storage_route_capacity)
        or injection + Decimal(values.other_storage_commitments) > Decimal(values.injection_limit)
        or Decimal(values.inventory) + Decimal(values.other_storage_commitments) + injection
        > Decimal(values.storage_capacity)
    ):
        raise InvalidPlan(
            "The proposed nomination exceeds available supply, route or storage limits."
        )
    if delivery == Decimal(values.delivery_quantity) and injection == Decimal(
        values.storage_quantity
    ):
        raise InvalidPlan("This nomination is already in place; there is no change to submit.")
    cost = injection * (Decimal(values.storage_fee) + Decimal(values.routing_fee))
    cost += abs(residual) * Decimal(values.imbalance_penalty)
    return NominationChange(
        assessment.position_id,
        values.gas_day,
        values.delivery_point,
        values.storage_point,
        values.unit,
        values.nomination_version,
        values.delivery_quantity,
        amount(delivery),
        values.storage_quantity,
        amount(injection),
        amount(residual),
        assessment.commodity_long,
        amount(cost),
    )


def reconcile(snapshot: PositionSnapshot, now: datetime) -> Assessment:
    if now.tzinfo is None:
        raise ValueError("Reconciliation needs an aware simulated clock.")
    sources = tuple(feed.id for feed in snapshot.feeds())
    findings: list[Finding] = []
    blockers: list[str] = []
    net = sum(
        (
            trade.quantity if trade.side == "buy" else -trade.quantity
            for trade in snapshot.etrm.trades
        ),
        Decimal("0"),
    )
    commodity_long = net - snapshot.forecast.demand
    imbalance = commodity_long - snapshot.nomination.storage_quantity
    mismatch = snapshot.nomination.delivery_quantity - snapshot.forecast.demand
    tolerance = snapshot.policy.tolerance

    def finding(
        code: str,
        expected: str,
        observed: str,
        explanation: str,
        *,
        block: bool = False,
        evidence: tuple[str, ...] = sources,
    ) -> None:
        findings.append(Finding(code, expected, observed, explanation, evidence))
        if block:
            blockers.append(code)

    if now >= snapshot.nomination.deadline:
        finding(
            "DEADLINE_PASSED",
            "Before nomination deadline",
            now.isoformat(),
            "The simulated nomination gate is closed.",
            block=True,
            evidence=(snapshot.nomination.id, snapshot.policy.id),
        )
    for feed in snapshot.feeds():
        age = (now - feed.observed_at).total_seconds()
        if age < 0 or age > snapshot.policy.source_max_age_seconds:
            code = "FUTURE_SOURCE" if age < 0 else "STALE_SOURCE"
            finding(
                code,
                "Fresh evidence from every source",
                feed.id,
                "Do not authorize against stale or future-dated source evidence.",
                block=True,
                evidence=(feed.id, snapshot.policy.id),
            )
    if snapshot.confirmation.status != "confirmed":
        finding(
            "MISSING_CONFIRMATION",
            "Confirmed executed position",
            snapshot.confirmation.status,
            "Counterparty evidence is not complete.",
            block=True,
            evidence=(snapshot.confirmation.id, snapshot.etrm.id),
        )
    elif snapshot.confirmation.confirmed_quantity != net:
        finding(
            "CONFIRMATION_MISMATCH",
            amount(net),
            amount(snapshot.confirmation.confirmed_quantity),
            "Executed trades and counterparty confirmation disagree.",
            block=True,
            evidence=(snapshot.confirmation.id, snapshot.etrm.id),
        )
    if net < 0 or snapshot.availability.quantity < net:
        finding(
            "SUPPLY_SHORTFALL",
            amount(net),
            amount(snapshot.availability.quantity),
            "This nomination-only workflow cannot create additional physical supply.",
            block=True,
            evidence=(snapshot.availability.id, snapshot.etrm.id),
        )
    if not snapshot.policy.permits_nomination_change and (
        abs(imbalance) > tolerance or abs(mismatch) > tolerance
    ):
        finding(
            "POLICY_BLOCKED",
            "Nomination changes permitted",
            "Disabled",
            "The agent cannot override the desk policy.",
            block=True,
            evidence=(snapshot.policy.id,),
        )
    storage_needed = commodity_long > 0 or snapshot.nomination.storage_quantity > 0
    if not snapshot.capacity.storage_route_open and storage_needed:
        finding(
            "STORAGE_ROUTE_RESTRICTED",
            "Storage route open",
            "Restricted",
            "The planned surplus cannot be routed into storage.",
            block=True,
            evidence=(snapshot.capacity.id, snapshot.nomination.id),
        )
    if abs(imbalance) > tolerance:
        finding(
            "LONG_PHYSICAL_POSITION" if imbalance > 0 else "SHORT_PHYSICAL_POSITION",
            f"Within +/-{tolerance} MMBtu",
            amount(imbalance),
            "Booked net supply minus forecast demand and nominated storage injection.",
            evidence=(snapshot.etrm.id, snapshot.forecast.id, snapshot.nomination.id),
        )
    if abs(mismatch) > tolerance:
        finding(
            "DELIVERY_NOMINATION_MISMATCH",
            amount(snapshot.forecast.demand),
            amount(snapshot.nomination.delivery_quantity),
            "The delivery nomination no longer matches forecast demand.",
            evidence=(snapshot.forecast.id, snapshot.nomination.id),
        )
    if snapshot.nomination.delivery_quantity > snapshot.capacity.delivery_capacity:
        finding(
            "DELIVERY_CAPACITY_EXCEEDED",
            amount(snapshot.capacity.delivery_capacity),
            amount(snapshot.nomination.delivery_quantity),
            "The outstanding delivery nomination exceeds available transport capacity.",
            evidence=(snapshot.nomination.id, snapshot.capacity.id),
        )
    required_injection = max(commodity_long, Decimal("0"))
    if required_injection > snapshot.capacity.storage_route_capacity:
        finding(
            "STORAGE_ROUTE_CAPACITY_INSUFFICIENT",
            amount(required_injection),
            amount(snapshot.capacity.storage_route_capacity),
            "Available transport cannot carry the proposed storage injection.",
            evidence=(snapshot.capacity.id, snapshot.etrm.id, snapshot.forecast.id),
        )
    if (
        required_injection + snapshot.storage.other_committed_injection
        > snapshot.storage.injection_limit
    ):
        finding(
            "STORAGE_INJECTION_LIMIT",
            amount(required_injection),
            amount(snapshot.storage.injection_limit - snapshot.storage.other_committed_injection),
            "The injection rate is already partly reserved or insufficient.",
            evidence=(snapshot.storage.id, snapshot.etrm.id, snapshot.forecast.id),
        )
    headroom = (
        snapshot.storage.capacity
        - snapshot.storage.inventory
        - snapshot.storage.other_committed_injection
    )
    if required_injection > headroom:
        finding(
            "STORAGE_HEADROOM_INSUFFICIENT",
            amount(required_injection),
            amount(headroom),
            "Physical storage headroom cannot hold the proposed injection.",
            evidence=(snapshot.storage.id, snapshot.etrm.id, snapshot.forecast.id),
        )
    causes: list[str] = []
    if abs(imbalance) > tolerance or abs(mismatch) > tolerance:
        if snapshot.forecast.previous_demand != snapshot.forecast.demand:
            causes.append("DEMAND_FORECAST_CHANGED")
            finding(
                "DEMAND_FORECAST_CHANGED",
                amount(snapshot.forecast.previous_demand),
                amount(snapshot.forecast.demand),
                "The current demand differs from its recorded prior forecast; "
                "compare timestamps with the outstanding nomination.",
                evidence=(snapshot.forecast.id, snapshot.nomination.id),
            )
        if snapshot.forecast.plant_status == "outage":
            causes.append("PLANT_OUTAGE")
        if snapshot.confirmation.status != "confirmed":
            causes.append("MISSING_CONFIRMATION")
        if not causes:
            causes.append("UNRESOLVED_SOURCE_DISAGREEMENT")
    if not snapshot.capacity.storage_route_open and storage_needed:
        causes.append("PIPELINE_RESTRICTION")
    if (
        required_injection > snapshot.capacity.storage_route_capacity
        or snapshot.nomination.delivery_quantity > snapshot.capacity.delivery_capacity
    ):
        causes.append("TRANSPORT_CAPACITY_CONSTRAINT")
    if required_injection > headroom:
        causes.append("STORAGE_CAPACITY_CONSTRAINT")
    inputs = PositionInputs(
        amount(net),
        amount(snapshot.availability.quantity),
        amount(snapshot.forecast.demand),
        amount(snapshot.nomination.delivery_quantity),
        amount(snapshot.nomination.storage_quantity),
        amount(snapshot.storage.inventory),
        amount(snapshot.storage.capacity),
        amount(snapshot.storage.other_committed_injection),
        amount(snapshot.storage.injection_limit),
        amount(snapshot.capacity.storage_route_capacity),
        amount(snapshot.capacity.delivery_capacity),
        amount(tolerance),
        amount(snapshot.market.storage_fee),
        amount(snapshot.market.routing_fee),
        amount(snapshot.market.imbalance_penalty),
        amount(snapshot.market.indicative_bid),
        snapshot.nomination.version,
        snapshot.nomination.id,
        snapshot.policy.id,
        snapshot.nomination.delivery_point,
        snapshot.nomination.storage_point,
        snapshot.gas_day.isoformat(),
        snapshot.unit,
    )
    digest = hashlib.sha256(
        json.dumps(
            {"snapshot": snapshot.model_dump(mode="json"), "check_version": CHECK_VERSION},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    assessment = Assessment(
        snapshot.id,
        snapshot.desk,
        inputs,
        amount(imbalance),
        amount(commodity_long),
        tuple(causes),
        tuple(findings),
        tuple(sorted(set(blockers))),
        (),
        sources,
        digest,
        snapshot.nomination.deadline.isoformat(),
        now.isoformat(),
    )
    alternatives = []
    needs_action = abs(imbalance) > tolerance or abs(mismatch) > tolerance
    if needs_action:
        indicative_proceeds = amount(
            max(commodity_long, Decimal("0")) * snapshot.market.indicative_bid
        )
        try:
            payload = prepare_change(assessment)
            alternate_blockers = ()
        except InvalidPlan as error:
            payload = None
            alternate_blockers = (str(error),)
        alternatives = [
            Alternative(
                "revise_and_store",
                "Revise delivery and nominate surplus to storage",
                payload is not None,
                "Keep all booked gas accounted for. Storage injection is nominated, not moved now; "
                "the commodity long remains inventory exposure.",
                payload.estimated_cost_usd if payload else None,
                "0",
                alternate_blockers,
                payload,
            ),
            Alternative(
                "sell_excess",
                "Sell the surplus",
                False,
                f"Indicative gross proceeds: {indicative_proceeds} "
                "USD, not profit or a firm executable quote.",
                None,
                "0",
                ("Firm bid, credit authorization and a trading connector are absent.",),
            ),
            Alternative(
                "leave_imbalance",
                "Leave the physical imbalance",
                False,
                "A material exposure acceptance is a separate accountable risk decision.",
                amount(abs(imbalance) * snapshot.market.imbalance_penalty),
                amount(imbalance),
                ("Risk acceptance is outside this nomination-only lab's authorization scope.",),
            ),
        ]
    return replace(assessment, alternatives=tuple(alternatives))


class PositionBook:
    def __init__(self, data: TradingData, path: Path | None = None) -> None:
        self.data = data
        self.path = path

    @classmethod
    def load(cls, path: Path | None = None) -> "PositionBook":
        content = (
            path.read_text(encoding="utf-8")
            if path is not None
            else files("workshop_lab")
            .joinpath("data", "position_book.json")
            .read_text(encoding="utf-8")
        )
        return cls(TradingData.model_validate_json(content), path)

    def position(self, identifier: str, principal: Principal) -> PositionSnapshot:
        value = next((item for item in self.data.positions if item.id == identifier), None)
        if value is None or value.desk not in principal.roles:
            raise AccessDenied("Position not found or not available to this demo desk.")
        return value

    def assess(
        self,
        identifier: str,
        principal: Principal,
        *,
        now: datetime | None = None,
        simulate_timeout: bool = False,
    ) -> Assessment:
        if simulate_timeout:
            raise ToolTimeout("Position reconciliation timed out; no nomination was submitted.")
        return reconcile(self.position(identifier, principal), now or self.data.simulated_start)

    def source_documents(self) -> tuple[Document, ...]:
        documents = {}
        for position in self.data.positions:
            for feed in position.feeds():
                document = Document(
                    feed.id,
                    f"Synthetic {type(feed).__name__} ({position.id})",
                    (),
                    frozenset({position.desk}),
                    feed.model_dump_json(),
                    isinstance(feed, DeskPolicy) and feed.permits_nomination_change,
                )
                if feed.id in documents:
                    raise SourceUnavailable("Source IDs must be unique across positions.")
                documents[feed.id] = document
        return tuple(documents.values())
