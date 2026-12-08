from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from .models import ACCOUNTS, Analysis, DataIssue, Dataset, Fact, Figure, FinanceError

ALL = "All segments"
PERCENT = Decimal("0.1")
METRICS = {
    "revenue": "Revenue",
    "cogs": "COGS",
    "gross_profit": "Gross profit",
    "gross_margin_pct": "Gross margin",
    "opex": "Opex",
    "operating_income": "Operating income",
}
ACCOUNT_METRIC = {"Revenue": "revenue", "COGS": "cogs", "Opex": "opex"}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def display(value: Decimal, unit: str) -> str:
    if unit == "%":
        return f"{value}%"
    text = f"{value:,.0f}" if value == value.to_integral_value() else f"{value:,.2f}"
    return f"{unit} {text}"


def percent(numerator: Decimal, denominator: Decimal) -> Decimal:
    return (numerator / denominator * 100).quantize(PERCENT, rounding=ROUND_HALF_UP)


class Calculator:
    """Builds figures from facts. Every figure records its formula and inputs."""

    def __init__(self, dataset: Dataset) -> None:
        self.dataset = dataset
        unusable = {tuple(key) for key in dataset.unusable}
        self.unusable = unusable
        self.groups: dict[tuple[str, str, str, str], list[Fact]] = defaultdict(list)
        for fact in dataset.facts:
            key = (fact.scenario, fact.period, fact.segment, fact.account)
            if key not in unusable:
                self.groups[key].append(fact)
        self.figures: dict[str, Figure] = {}
        self.issues: list[DataIssue] = []
        self.used: set[str] = set()

    def segments(self) -> list[str]:
        return sorted({key[2] for key in self.groups} | {key[2] for key in self.unusable})

    def periods(self, scenario: str | None = None) -> list[str]:
        keys = set(self.groups) | self.unusable
        return sorted({key[1] for key in keys if scenario in (None, key[0])})

    def _add(self, figure: Figure) -> Figure:
        self.figures[figure.id] = figure
        return figure

    def _omit(self, label: str, reason: str) -> None:
        self.issues.append(DataIssue(kind="not_calculated", detail=f"{label}: {reason}"))

    def base(self, prefix: str, scenario: str, period: str, segment: str, account: str):
        key = (scenario, period, segment, account)
        label = f"{segment} {period} {scenario.lower()} {METRICS[ACCOUNT_METRIC[account]]}"
        if key in self.unusable:
            self._omit(label, "input data has an issue.")
            return None
        facts = self.groups.get(key)
        if not facts:
            self._omit(label, "no rows in the source.")
            return None
        currency = facts[0].currency
        value = sum((fact.amount for fact in facts), Decimal(0))
        self.used.update(fact.id for fact in facts)
        return self._add(
            Figure(
                id=f"{prefix}:{slug(segment)}:{ACCOUNT_METRIC[account]}",
                label=label,
                segment=segment,
                period=period,
                metric=ACCOUNT_METRIC[account],
                value=value,
                unit=currency,
                display=display(value, currency),
                formula=" + ".join(fact.id for fact in facts)
                if len(facts) > 1
                else f"= {facts[0].id}",
                inputs=[fact.id for fact in facts],
            )
        )

    def derived(self, figure_id: str, label: str, metric: str, parts, operation: str):
        """Combine figures; `parts` are (sign, figure) pairs or a ratio pair for percents."""

        if any(figure is None for _, figure in parts):
            self._omit(label, "an input figure is not available.")
            return None
        figures = [figure for _, figure in parts]
        units = {figure.unit for figure in figures}
        if len(units) > 1:
            self.issues.append(
                DataIssue(
                    kind="mixed_currency",
                    detail=f"{label}: inputs use {', '.join(sorted(units))}. Not calculated.",
                )
            )
            return None
        first = figures[0]
        if operation == "percent":
            numerator, denominator = figures
            if denominator.value == 0:
                self._omit(label, "denominator is zero.")
                return None
            value = percent(numerator.value, abs(denominator.value))
            unit = "%"
            formula = f"{numerator.id} / |{denominator.id}| x 100"
        else:
            value = sum((sign * figure.value for sign, figure in parts), Decimal(0))
            unit = first.unit
            formula = " ".join(
                f"{'+' if sign > 0 else '-'} {figure.id}" for sign, figure in parts
            ).removeprefix("+ ")
        return self._add(
            Figure(
                id=figure_id,
                label=label,
                segment=first.segment,
                period=first.period,
                metric=metric,
                value=value,
                unit=unit,
                display=display(value, unit),
                formula=formula,
                inputs=[figure.id for figure in figures],
            )
        )

    def statement(self, prefix: str, scenario: str, period: str, segment: str) -> dict:
        """Revenue through operating income for one segment."""

        figures = {
            ACCOUNT_METRIC[account]: self.base(prefix, scenario, period, segment, account)
            for account in ACCOUNTS
        }
        return self._complete(prefix, segment, period, scenario, figures)

    def _complete(self, prefix, segment, period, scenario, figures) -> dict:
        def label(metric: str) -> str:
            return f"{segment} {period} {scenario.lower()} {METRICS[metric]}"

        base = f"{prefix}:{slug(segment)}"
        figures["gross_profit"] = self.derived(
            f"{base}:gross_profit",
            label("gross_profit"),
            "gross_profit",
            [(1, figures["revenue"]), (-1, figures["cogs"])],
            "sum",
        )
        figures["gross_margin_pct"] = self.derived(
            f"{base}:gross_margin_pct",
            label("gross_margin_pct"),
            "gross_margin_pct",
            [(1, figures["gross_profit"]), (1, figures["revenue"])],
            "percent",
        )
        figures["operating_income"] = self.derived(
            f"{base}:operating_income",
            label("operating_income"),
            "operating_income",
            [(1, figures["gross_profit"]), (-1, figures["opex"])],
            "sum",
        )
        return figures

    def total(self, prefix: str, scenario: str, period: str, statements: list[dict]) -> dict:
        totals = {}
        for metric in ("revenue", "cogs", "opex"):
            parts = [(1, statement[metric]) for statement in statements]
            label = f"{ALL} {period} {scenario.lower()} {METRICS[metric]}"
            figure = self.derived(f"{prefix}:{slug(ALL)}:{metric}", label, metric, parts, "sum")
            if figure is not None:
                figure = figure.model_copy(update={"segment": ALL})
                self.figures[figure.id] = figure
            totals[metric] = figure
        return self._complete(prefix, ALL, period, scenario, totals)


def _analysis(kind: str, parameters: dict[str, str], dataset: Dataset, calc: Calculator):
    digest = hashlib.sha256(
        f"{kind}|{sorted(parameters.items())}|{dataset.name}|{dataset.sha256}".encode()
    ).hexdigest()[:12]
    return Analysis(
        id=f"fin-{kind}-{digest}",
        kind=kind,
        parameters=parameters,
        source=dataset.source,
        dataset=dataset.name,
        computed_at=datetime.now(UTC),
        figures=list(calc.figures.values()),
        facts=[fact for fact in dataset.facts if fact.id in calc.used],
        issues=dataset.issues + calc.issues,
    )


def _check_period(calc: Calculator, period: str, scenario: str | None = None) -> None:
    periods = calc.periods(scenario)
    if period not in periods:
        raise FinanceError(f"Period {period!r} not found. Periods: {', '.join(periods)}.")


def summarize(dataset: Dataset, period: str, scenario: str = "Actual") -> Analysis:
    """Segment income statement for one period and scenario, with an all-segments total."""

    calc = Calculator(dataset)
    _check_period(calc, period, scenario)
    prefix = f"summary:{period}:{scenario.lower()}"
    statements = [calc.statement(prefix, scenario, period, segment) for segment in calc.segments()]
    calc.total(prefix, scenario, period, statements)
    return _analysis("summary", {"period": period, "scenario": scenario}, dataset, calc)


def variance(dataset: Dataset, period: str) -> Analysis:
    """Actual against budget for each segment and account, plus operating income."""

    calc = Calculator(dataset)
    _check_period(calc, period, "Actual")
    _check_period(calc, period, "Budget")
    prefix = f"variance:{period}"
    for segment in calc.segments():
        sides = {
            scenario: calc.statement(f"{prefix}:{scenario.lower()}", scenario, period, segment)
            for scenario in ("Actual", "Budget")
        }
        for metric in ("revenue", "cogs", "opex", "operating_income"):
            actual, budget = sides["Actual"][metric], sides["Budget"][metric]
            label = f"{segment} {period} {METRICS[metric]} vs budget"
            delta = calc.derived(
                f"{prefix}:delta:{slug(segment)}:{metric}",
                label,
                f"{metric}_variance",
                [(1, actual), (-1, budget)],
                "sum",
            )
            calc.derived(
                f"{prefix}:delta_pct:{slug(segment)}:{metric}",
                f"{label} %",
                f"{metric}_variance_pct",
                [(1, delta), (1, budget)],
                "percent",
            )
    return _analysis("variance", {"period": period}, dataset, calc)


def trend(
    dataset: Dataset, segment: str, metric: str = "revenue", scenario: str = "Actual"
) -> Analysis:
    """Quarter-on-quarter change for one segment metric."""

    calc = Calculator(dataset)
    if segment not in calc.segments():
        raise FinanceError(
            f"Segment {segment!r} not found. Segments: {', '.join(calc.segments())}."
        )
    if metric not in METRICS or metric == "gross_margin_pct":
        allowed = [m for m in METRICS if m != "gross_margin_pct"]
        raise FinanceError(f"Metric must be one of: {', '.join(allowed)}.")
    previous = None
    for period in calc.periods(scenario):
        statement = calc.statement(f"trend:{period}:{scenario.lower()}", scenario, period, segment)
        current = statement[metric]
        if current is not None and previous is not None:
            change = calc.derived(
                f"trend:{period}:{slug(segment)}:{metric}_change",
                f"{segment} {period} {METRICS[metric]} change",
                f"{metric}_change",
                [(1, current), (-1, previous)],
                "sum",
            )
            calc.derived(
                f"trend:{period}:{slug(segment)}:{metric}_change_pct",
                f"{segment} {period} {METRICS[metric]} change %",
                f"{metric}_change_pct",
                [(1, change), (1, previous)],
                "percent",
            )
        previous = current
    parameters = {"segment": segment, "metric": metric, "scenario": scenario}
    return _analysis("trend", parameters, dataset, calc)


def resolve_cells(analysis: Analysis, figure_id: str) -> list[str]:
    """Source cells or rows behind a figure, following derived inputs."""

    figures, facts = analysis.figure_map(), analysis.fact_map()
    cells: list[str] = []
    pending = [figure_id]
    seen: set[str] = set()
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        if current in facts:
            cells.append(facts[current].citation)
        elif current in figures:
            pending.extend(figures[current].inputs)
    return sorted(set(cells))
