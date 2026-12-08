from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .compare import compare_documents
from .extraction import Extractor, LocalExtractor
from .models import ComparisonReport, ContractError, Side
from .samples import markdown_to_pdf


def samples_dir() -> Path:
    module = Path(__file__).resolve()
    packaged = module.with_name("data")
    return packaged if packaged.is_dir() else module.parents[3] / "fixtures" / "contracts"


def _cases() -> dict[str, Any]:
    module = Path(__file__).resolve()
    packaged = module.with_name("data") / "evals.json"
    path = (
        packaged if packaged.is_file() else module.parents[3] / "fixtures" / "contracts-evals.json"
    )
    try:
        definition = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ContractError(f"Cannot read evaluation cases: {path}") from error
    if not isinstance(definition.get("cases"), list) or not definition["cases"]:
        raise ContractError("Evaluation cases file has no cases.")
    return definition


def _load(name: str, side: Side, as_pdf: bool, extractor: Extractor):
    path = samples_dir() / name
    if not path.is_file():
        raise ContractError(f"Sample not found: {path}")
    data = path.read_bytes()
    filename = path.name
    if as_pdf:
        data = markdown_to_pdf(data.decode("utf-8"))
        filename = f"{path.stem}.pdf"
    return extractor.extract(data, filename, side)


def check_case(case: dict[str, Any], report: ComparisonReport) -> list[dict[str, Any]]:
    findings = {finding.term: finding for finding in report.findings}
    agent = report.reviewer == "foundry-agent"
    accepts = case.get("agent_accepts", {}) if agent else {}
    checks: list[dict[str, Any]] = []
    for term, status in case["expected"].items():
        finding = findings.get(term)
        allowed = accepts.get(term, [status])
        actual = finding.status if finding else None
        checks.append(
            {
                "check": f"status:{term}",
                "passed": actual in allowed,
                "expected": allowed if len(allowed) > 1 else allowed[0],
                "actual": actual,
            }
        )
    if case.get("exact_terms"):
        extra = sorted(set(findings) - set(case["expected"]))
        checks.append({"check": "no_unexpected_terms", "passed": not extra, "actual": extra})
    for term, (a_values, b_values) in case.get("values", {}).items():
        finding = findings.get(term)
        actual = [finding.a_values, finding.b_values] if finding else None
        checks.append(
            {
                "check": f"values:{term}",
                "passed": actual == [a_values, b_values],
                "expected": [a_values, b_values],
                "actual": actual,
            }
        )
    clause_ids = {c.id for c in report.document_a.clauses + report.document_b.clauses}
    uncited = []
    for finding in report.findings:
        sides = [finding.a, finding.b]
        if finding.status == "missing":
            sides = [side for side in sides if side]
        for side in sides:
            if not side or any(
                c.clause_id not in clause_ids or " p." not in c.citation or not c.quote
                for c in side
            ):
                uncited.append(finding.term)
                break
    checks.append({"check": "citations_with_pages", "passed": not uncited, "actual": uncited})
    if agent:
        checks.append({"check": "summary", "passed": bool(report.summary.strip())})
    return checks


def evaluate(
    extractor: Extractor | None = None, review=None, out: Path | None = None
) -> dict[str, Any]:
    """Run every evaluation case; `review` optionally post-processes each rules report."""

    definition = _cases()
    extractor = extractor or LocalExtractor()
    results = []
    for case in definition["cases"]:
        as_pdf = bool(case.get("as_pdf")) or extractor.name != "local"
        try:
            a = _load(case["a"], "A", as_pdf, extractor)
            b = _load(case["b"], "B", as_pdf, extractor)
            report = compare_documents(a, b)
            if review is not None:
                report = review(report)
        except ContractError as error:
            results.append({"id": case["id"], "passed": False, "error": str(error), "checks": []})
            continue
        checks = check_case(case, report)
        results.append(
            {
                "id": case["id"],
                "passed": all(check["passed"] for check in checks),
                "counts": report.counts(),
                "checks": checks,
            }
        )
    total = sum(len(r["checks"]) for r in results)
    passed_checks = sum(c["passed"] for r in results for c in r["checks"])
    summary = {
        "version": definition.get("version"),
        "evaluated_at": datetime.now(UTC).isoformat(),
        "extractor": extractor.name,
        "reviewer": "foundry-agent" if review is not None else "rules",
        "cases": len(results),
        "cases_passed": sum(r["passed"] for r in results),
        "checks": total,
        "checks_passed": passed_checks,
        "passed": all(r["passed"] for r in results),
        "results": results,
    }
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary
