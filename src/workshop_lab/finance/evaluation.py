from __future__ import annotations

import io
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from .agent import review_with_rules
from .calc import resolve_cells, summarize, trend, variance
from .models import Analysis, Dataset, FinanceError
from .sources import ExcelSource, parse_number, samples_dir


def _cases() -> dict[str, Any]:
    module = Path(__file__).resolve()
    packaged = module.with_name("data") / "evals.json"
    path = packaged if packaged.is_file() else module.parents[3] / "fixtures" / "finance-evals.json"
    try:
        definition = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise FinanceError(f"Cannot read evaluation cases: {path}") from error
    if not isinstance(definition.get("cases"), list) or not definition["cases"]:
        raise FinanceError("Evaluation cases file has no cases.")
    return definition


def run_analysis(dataset: Dataset, kind: str, parameters: dict[str, str]) -> Analysis:
    if kind == "summary":
        return summarize(dataset, parameters["period"], parameters.get("scenario", "Actual"))
    if kind == "variance":
        return variance(dataset, parameters["period"])
    if kind == "trend":
        return trend(
            dataset,
            parameters["segment"],
            parameters.get("metric", "revenue"),
            parameters.get("scenario", "Actual"),
        )
    raise FinanceError(f"Unknown analysis {kind!r}.")


def _cell_values(path: Path) -> dict[str, Any]:
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(path.read_bytes()), data_only=True)
    values = {}
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                values[f"{path.name}:{sheet.title}!{cell.coordinate}"] = cell.value
    return values


def check_case(case: dict[str, Any], analysis: Analysis, path: Path) -> list[dict[str, Any]]:
    figures = analysis.figure_map()
    checks: list[dict[str, Any]] = []
    for figure_id, expected in case.get("expected", {}).items():
        actual = figures[figure_id].display if figure_id in figures else None
        checks.append(
            {
                "check": f"figure:{figure_id}",
                "passed": actual == expected,
                "expected": expected,
                "actual": actual,
            }
        )
    for figure_id in case.get("absent", []):
        checks.append(
            {"check": f"absent:{figure_id}", "passed": figure_id not in figures, "actual": None}
        )
    for figure_id, cells in case.get("input_cells", {}).items():
        actual = resolve_cells(analysis, figure_id) if figure_id in figures else None
        checks.append(
            {
                "check": f"cells:{figure_id}",
                "passed": actual == sorted(cells),
                "expected": sorted(cells),
                "actual": actual,
            }
        )
    kinds = sorted({i.kind for i in analysis.issues if i.kind != "not_calculated"})
    checks.append(
        {
            "check": "data_issues",
            "passed": kinds == sorted(case.get("issues", [])),
            "expected": sorted(case.get("issues", [])),
            "actual": kinds,
        }
    )
    cells = _cell_values(path)

    def cell_amount(citation: str) -> Decimal | None:
        value = cells.get(citation)
        if isinstance(value, str):
            return parse_number(value)
        return None if value is None or isinstance(value, bool) else Decimal(str(value))

    mismatched = [fact.id for fact in analysis.facts if cell_amount(fact.citation) != fact.amount]
    checks.append(
        {"check": "citations_match_cells", "passed": not mismatched, "actual": mismatched}
    )
    facts = analysis.fact_map()
    unbalanced = [
        figure.id
        for figure in analysis.figures
        if figure.inputs
        and all(i in facts for i in figure.inputs)
        and sum((facts[i].amount for i in figure.inputs), Decimal(0)) != figure.value
    ]
    checks.append(
        {"check": "base_figures_sum_inputs", "passed": not unbalanced, "actual": unbalanced}
    )
    return checks


def evaluate(review=None, out: Path | None = None) -> dict[str, Any]:
    """Run every evaluation case; `review` adds a narrative that must pass validation."""

    definition = _cases()
    review = review or review_with_rules
    results = []
    for case in definition["cases"]:
        path = samples_dir() / case["workbook"]
        try:
            analysis = run_analysis(ExcelSource(path).load(), case["analysis"], case["parameters"])
            checks = check_case(case, analysis, path)
            try:
                narrated = review(analysis)
                cited = all(f.figure_ids for f in narrated.narrative.findings)
                checks.append(
                    {
                        "check": "narrative_validated",
                        "passed": cited and bool(narrated.narrative.findings),
                        "actual": len(narrated.narrative.findings),
                    }
                )
            except FinanceError as error:
                checks.append(
                    {"check": "narrative_validated", "passed": False, "actual": str(error)}
                )
        except FinanceError as error:
            results.append({"id": case["id"], "passed": False, "error": str(error), "checks": []})
            continue
        results.append(
            {
                "id": case["id"],
                "passed": all(check["passed"] for check in checks),
                "figures": len(analysis.figures),
                "checks": checks,
            }
        )
    total = sum(len(r["checks"]) for r in results)
    summary = {
        "version": definition.get("version"),
        "evaluated_at": datetime.now(UTC).isoformat(),
        "reviewer": "rules" if review is review_with_rules else "foundry-agent",
        "cases": len(results),
        "cases_passed": sum(r["passed"] for r in results),
        "checks": total,
        "checks_passed": sum(c["passed"] for r in results for c in r["checks"]),
        "passed": all(r["passed"] for r in results),
        "results": results,
    }
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary
