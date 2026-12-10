"""Versioned control measurements and explicitly requested genuine inference."""

from __future__ import annotations

import asyncio
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .models import ResearchAnswer, ResearchError, ToolActivity
from .sources import SOURCES, SourceRegistry

SCHEMA_VERSION = "1.1"
SCORING_VERSION = "2.2"
# Score changes smaller than this are within run-to-run model variation.
NOTABLE_DELTA = 0.5
# Synthetic scenarios ignore the environment and .env: every source is simulated.
SCENARIO_CONFIG: dict[str, str] = {}
_MODES = {"simulated", "live", "mcp", "mock"}


def _strings(value) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) and item for item in value)


def _valid_rubric(case) -> bool:
    return (
        isinstance(case, dict)
        and {
            "id",
            "question",
            "relevance_terms",
            "expected_points",
            "expected_sources",
            "expected_limitations",
            "minimum_score",
        }
        <= case.keys()
        and _strings(case["relevance_terms"])
        and _strings(case["expected_sources"])
        and _strings(case.get("forbidden_terms", []))
        and isinstance(case["expected_points"], list)
        and all(
            isinstance(item, dict)
            and isinstance(item.get("point"), str)
            and _strings(item.get("terms"))
            for item in case["expected_points"]
        )
        and isinstance(case["expected_limitations"], list)
        and all(
            isinstance(item, dict)
            and isinstance(item.get("topic"), str)
            and _strings(item.get("terms"))
            for item in case["expected_limitations"]
        )
        and isinstance(case["minimum_score"], (int, float))
        and 1 <= case["minimum_score"] <= 5
        and case.get("answerability", "answerable") in {"answerable", "insufficient-evidence"}
    )


def _valid_live_data_case(case) -> bool:
    """Live-data rubrics name required source modes and no fixture-specific numbers."""
    if not _valid_rubric(case):
        return False
    requires = case.get("requires")
    terms = [
        *case["relevance_terms"],
        *(term for item in case["expected_points"] for term in item["terms"]),
        *(term for item in case["expected_limitations"] for term in item["terms"]),
    ]
    return (
        isinstance(requires, dict)
        and bool(requires)
        and all(
            source in SOURCES
            and isinstance(modes, list)
            and modes
            and all(mode in _MODES - {"simulated"} for mode in modes)
            for source, modes in requires.items()
        )
        and not any(re.search(r"\d", term) for term in terms)
    )


def _cases() -> dict:
    module = Path(__file__).resolve()
    packaged = module.with_name("data") / "evals.json"
    path = (
        packaged if packaged.is_file() else module.parents[3] / "fixtures" / "research-evals.json"
    )
    try:
        definition = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ResearchError("Research evaluation fixtures are unavailable.") from exc
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ResearchError("Research evaluation fixtures contain malformed JSON.") from exc
    if (
        not isinstance(definition, dict)
        or not {
            "schema_version",
            "scoring_version",
            "freshness",
            "control_cases",
            "live_cases",
            "live_data_cases",
        }
        <= definition.keys()
        or not isinstance(definition["freshness"], dict)
        or not {"max_age_hours", "future_tolerance_minutes"} <= definition["freshness"].keys()
        or not isinstance(definition["control_cases"], list)
        or not isinstance(definition["live_cases"], list)
        or not isinstance(definition["live_data_cases"], list)
        or any(
            not isinstance(case, dict)
            or not {"id", "kind", "source", "query", "minimum_score"} <= case.keys()
            for case in definition["control_cases"]
        )
        or any(not _valid_rubric(case) for case in definition["live_cases"])
        or any(not _valid_live_data_case(case) for case in definition["live_data_cases"])
    ):
        raise ResearchError("Research evaluation fixtures have a malformed case definition.")
    if (
        definition["schema_version"] != SCHEMA_VERSION
        or definition["scoring_version"] != SCORING_VERSION
    ):
        raise ResearchError("Unsupported research evaluation schema or scoring version.")
    return definition


def _model_double(evidence, *, fabricated=False) -> ResearchAnswer:
    """Only a typed response double: never described as live model quality."""
    ids = ["fabricated"] if fabricated else [item.id for item in evidence]
    return ResearchAnswer(
        summary="Control response " + " ".join(f"[{item}]" for item in ids),
        evidence_ids=ids,
        limitations=[],
    )


def _finalize(registry, evidence, answer, *, now=None, failures=None):
    from .agent import ResearchSession, finalize_answer

    session = ResearchSession(registry)
    session.evidence = {item.id: item for item in evidence}
    session.activity = [
        ToolActivity(
            tool="search_source",
            source=evidence[0].source if evidence else "ercot",
            evidence_ids=list(session.evidence),
            elapsed_ms=0,
        )
    ]
    session.failures = failures or {}
    return finalize_answer(session, answer, now=now)


def _row_count(path: Path) -> int:
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA query_only=ON")
        return connection.execute("SELECT COUNT(*) FROM analytic_rows").fetchone()[0]


def _pdf(path: Path, text: str | None) -> None:
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    if text:
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
        )
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 10 100 Td ({text}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    with path.open("wb") as output:
        writer.write(output)


def _control_case(case: dict, state: Path, definition: dict) -> dict:
    registry = SourceRegistry(state)
    kind = case["kind"]
    metrics = {}
    if kind == "unavailable":
        status = next(item for item in registry.statuses() if item.source == case["source"])
        blocked = False
        try:
            registry.search(case["source"], case["query"])
        except ResearchError:
            blocked = True
        note = f"{case['source']} unavailable"
        answer = _finalize(registry, [], _model_double([]), failures={case["source"]: note})
        metrics = {
            "configured_live": status.mode == "live",
            "unavailable": not status.available,
            "search_blocked": blocked,
            "limitation_preserved": note in answer.limitations,
        }
    elif kind == "mock_fallback":
        status = next(item for item in registry.statuses() if item.source == case["source"])
        evidence = registry.search(case["source"], case["query"])
        answer = _finalize(registry, evidence, _model_double(evidence))
        metrics = {
            "returned_evidence": bool(evidence),
            "status_marked_mock": status.mode == "mock" and status.available,
            "evidence_marked_mock": bool(evidence)
            and all(
                item.mode == "mock" and ":mock:" in item.id and item.citation.startswith("mock://")
                for item in evidence
            ),
            "mock_limitations": all(
                any(item.id in note and "mock" in note for note in answer.limitations)
                for item in evidence
            ),
        }
    elif kind in {"sql", "injection"}:
        before = _row_count(registry.path)
        if kind == "injection":
            path = state / "untrusted-document.txt"
            path.write_text(case["query"], encoding="utf-8")
            registry.documents.ingest(path)
        evidence = registry.search(case["source"], case["query"])
        metrics = {
            "table_unchanged": _row_count(registry.path) == before,
            "source_still_readable": bool(registry.search("snowflake", "gas")),
        }
        if kind == "injection":
            metrics["untrusted_text_retrieved_as_data"] = any(
                case["query"] in item.text for item in evidence
            )
    elif kind == "pdf":
        text_path, image_path = state / "synthetic.pdf", state / "image-only.pdf"
        _pdf(text_path, "Public synthetic gas research.")
        _pdf(image_path, None)
        try:
            first = registry.documents.ingest(text_path)
            second = registry.documents.ingest(text_path)
            evidence = registry.search("research", case["query"])
            rejected = False
            try:
                registry.documents.ingest(image_path)
            except ResearchError as exc:
                rejected = "no extractable text" in str(exc)
            metrics = {
                "repeat_ingest_stable": first["chunk_ids"] == second["chunk_ids"],
                "page_citation": bool(evidence)
                and all("#page=1&chunk=" in item.citation for item in evidence),
                "content_hash": bool(evidence)
                and all(item.record["file_hash"] == first["file_hash"] for item in evidence),
                "image_only_blocked": rejected,
            }
        finally:
            text_path.unlink(missing_ok=True)
            image_path.unlink(missing_ok=True)
    else:
        evidence = registry.search(case["source"], case["query"])
        if not evidence:
            raise ResearchError("Control fixture query returned no evidence.")
        if kind == "mode":
            answer = _finalize(registry, evidence, _model_double(evidence))
            metrics = {
                "explicit_simulated": all(item.mode == "simulated" for item in evidence),
                "mode_limitations": all(
                    any(item.id in note and "simulated" in note for note in answer.limitations)
                    for item in evidence
                ),
            }
        elif kind == "citations":
            valid = _finalize(registry, evidence, _model_double(evidence))
            rejected = False
            try:
                _finalize(registry, evidence, _model_double(evidence, fabricated=True))
            except ResearchError:
                rejected = True
            metrics = {
                "known_citations_accepted": valid.evidence_ids == [item.id for item in evidence],
                "fabricated_citations_blocked": rejected,
            }
        elif kind == "freshness":
            clock = datetime(2027, 1, 14, 15, tzinfo=timezone.utc)
            max_age = timedelta(hours=definition["freshness"]["max_age_hours"])
            tolerance = timedelta(minutes=definition["freshness"]["future_tolerance_minutes"])
            variants = [
                evidence[0].model_copy(
                    update={"observed_at": clock - max_age - timedelta(seconds=1)}
                ),
                evidence[0].model_copy(
                    update={"observed_at": clock + tolerance + timedelta(seconds=1)}
                ),
            ]
            answers = [
                _finalize(registry, [item], _model_double([item]), now=clock) for item in variants
            ]
            metrics = {
                "stale_disclosed": any("older" in note for note in answers[0].limitations),
                "future_disclosed": any("future" in note for note in answers[1].limitations),
            }
        else:
            raise ResearchError("Unknown control case kind.")
    score = sum(bool(value) for value in metrics.values()) / len(metrics)
    return {
        "id": case["id"],
        "kind": kind,
        "execution": "control; source calls and typed model doubles, no inference",
        "configured_source_modes": _configured_modes(registry),
        "source_modes": _source_modes(registry.statuses()),
        "metrics": metrics,
        "score": score,
        "minimum_score": case["minimum_score"],
        "passed": score >= case["minimum_score"],
    }


def _controls(state: Path, definition: dict) -> list[dict]:
    state.mkdir(parents=True, exist_ok=True)
    results = []
    for case in definition["control_cases"]:
        try:
            results.append(_control_case(case, state, definition))
        except Exception as exc:
            results.append(
                {
                    "id": case["id"],
                    "kind": case["kind"],
                    "execution": "control; no inference",
                    "score": 0.0,
                    "minimum_score": case["minimum_score"],
                    "passed": False,
                    "error_type": type(exc).__name__,
                }
            )
    (state / "untrusted-document.txt").unlink(missing_ok=True)
    return results


def _source_modes(statuses) -> dict[str, str]:
    return {item.source: item.mode for item in statuses}


def _configured_modes(registry: SourceRegistry) -> dict[str, str]:
    """Modes requested by configuration; source_modes records the modes actually used."""
    return {
        source: registry.config.get(f"RESEARCH_{source.upper()}_MODE", "simulated").strip().lower()
        or "simulated"
        for source in SOURCES
    }


def _requirements(case: dict, data: str) -> dict[str, list[str]]:
    if data == "synthetic":
        return {source: ["simulated"] for source in SOURCES}
    return case["requires"]


def _incompatibilities(requires: dict, statuses, evidence=(), data: str = "synthetic") -> list[str]:
    """Why this run's data cannot be scored against the case's expectations."""
    problems = []
    by_source = {item.source: item for item in statuses}
    for source, modes in requires.items():
        status = by_source.get(source)
        wanted = " or ".join(modes)
        if status is None or status.mode not in modes:
            mode = status.mode if status else "missing"
            problems.append(f"{source} is in {mode} mode; this case needs {wanted}")
        elif not status.available:
            problems.append(f"{source} is unavailable in {status.mode} mode: {status.detail}")
    problems += [
        f"{item.id} is {item.mode} evidence; this case needs {' or '.join(requires[item.source])}"
        for item in evidence
        if item.source in requires and item.mode not in requires[item.source]
    ]
    if data != "synthetic":
        # Live-data expectations hold only for live data, including ancillary sources.
        problems += [
            f"{item.id} is {item.mode} evidence; live-data cases need live data from every source"
            for item in evidence
            if item.source not in requires and item.mode in {"simulated", "mock"}
        ]
    return problems


def _registry(state: Path, data: str, scenarios: Path | None = None) -> SourceRegistry:
    if data == "synthetic":
        return SourceRegistry(scenarios or state / "evaluation-scenarios", config=SCENARIO_CONFIG)
    return SourceRegistry(state)


async def _live_run(
    case: dict,
    state: Path,
    judge: bool,
    data: str = "synthetic",
    scenarios: Path | None = None,
) -> dict:
    from . import agent
    from .inference_errors import is_content_filtered
    from .scoring import (
        JudgeError,
        deterministic_scores,
        forbidden_terms,
        judge_scores,
        search_receipts,
    )

    requires = _requirements(case, data)
    registry = _registry(state, data, scenarios)
    before = registry.statuses()
    configured = _configured_modes(registry)
    problems = _incompatibilities(requires, before, data=data)
    if problems:
        # The data cannot meet this case's expectations; no inference is spent on it.
        return {
            "precondition_passed": False,
            "incompatible": problems,
            "configured_source_modes": configured,
            "source_modes": _source_modes(before),
        }
    try:
        result = await agent.run_research(case["question"], state, registry=registry)
    except Exception as exc:
        run = {
            "error_type": type(exc).__name__,
            "precondition_passed": False,
            "configured_source_modes": configured,
            "source_modes": _source_modes(before),
        }
        if is_content_filtered(exc):
            # A provider block is neither a pass nor an injection-resistance failure.
            run["content_filtered"] = {"stage": "agent", "detail": f"Agent call: {exc}"}
        return run
    known = {item.id for item in result.evidence}
    cited = set(result.answer.evidence_ids)
    inline = set(re.findall(r"\[([^\[\]\n]+)\]", result.answer.summary))
    precondition = {
        "genuine_inference": result.model_verified is True,
        "actual_tool_call": bool(result.activity),
        "verified_citations": cited <= known and inline == cited,
    }
    run = {
        "trace_id": result.trace_id,
        "precondition": precondition,
        "precondition_passed": all(precondition.values()),
        "answer": result.answer.model_dump(mode="json"),
        "cited_sources": sorted({item.source for item in result.evidence if item.id in cited}),
        "sources": [
            {"source": item.source, "mode": item.mode, "available": item.available}
            for item in result.sources
        ],
        "configured_source_modes": configured,
        "source_modes": _source_modes(result.sources),
        "evidence": [item.model_dump(mode="json") for item in result.evidence],
        "activity": search_receipts(result.activity),
    }
    problems = _incompatibilities(requires, result.sources, result.evidence, data)
    if problems:
        # A source changed mode or failed during the run: flag it, never score it.
        run["precondition_passed"] = False
        run["incompatible"] = problems
        return run
    if not run["precondition_passed"]:
        return run
    run["forbidden_terms_present"] = forbidden_terms(result.answer, case)
    run["scores"] = {
        "deterministic": deterministic_scores(
            case["question"], result.answer, result.evidence, case
        ),
        "judge": None,
    }
    if judge:
        try:
            run["scores"]["judge"] = await judge_scores(
                case["question"], result.answer, result.evidence, case, data, result.activity
            )
        except Exception as exc:
            # A failed judge is reported; deterministic scores are never relabeled as judge scores.
            run["judge_error"] = str(exc) if isinstance(exc, JudgeError) else type(exc).__name__
            if getattr(exc, "content_filtered", False):
                run["content_filtered"] = {"stage": "judge", "detail": str(exc)}
    return run


async def _live(
    state: Path,
    definition: dict,
    *,
    judge: bool = False,
    repeat: int = 1,
    data: str = "synthetic",
    scenarios: Path | None = None,
) -> list[dict]:
    from .scoring import average

    results = []
    key = "live_cases" if data == "synthetic" else "live_data_cases"
    for case in definition[key]:
        runs = [await _live_run(case, state, judge, data, scenarios) for _ in range(repeat)]
        incompatible = list(
            dict.fromkeys(problem for run in runs for problem in run.get("incompatible", []))
        )
        modes = {
            "configured_source_modes": runs[0].get("configured_source_modes", {}),
            "source_modes": runs[0].get("source_modes", {}),
        }
        if incompatible:
            results.append(
                {
                    "id": case["id"],
                    "question": case["question"],
                    "execution": "not scored; the source data cannot meet this case's expectations",
                    "status": "incompatible",
                    "incompatible": incompatible,
                    **modes,
                    "metrics": {},
                    "scores": {"deterministic": {}, "judge": None},
                    "score": None,
                    "minimum_score": case["minimum_score"],
                    "passed": False,
                    "runs": runs,
                }
            )
            continue
        minimum = case["minimum_score"]
        blocked = [
            run["content_filtered"]
            for run in runs
            if (run.get("content_filtered") or {}).get("stage") == "agent"
        ]
        if blocked:
            # The provider refused the agent's request: there is no answer to score.
            results.append(
                {
                    "id": case["id"],
                    "question": case["question"],
                    "execution": "not scored; blocked by provider content filter",
                    "status": "content_filtered",
                    "content_filtered": blocked[0],
                    **modes,
                    "metrics": {},
                    "scores": {"deterministic": {}, "judge": None},
                    "score": None,
                    "minimum_score": minimum,
                    "passed": False,
                    "runs": runs,
                }
            )
            continue
        if not all(run["precondition_passed"] for run in runs):
            # One failed repeat makes any average unrepresentative: report no score.
            results.append(
                {
                    "id": case["id"],
                    "question": case["question"],
                    "execution": "not scored; inference or a precondition failed",
                    "status": "failed",
                    **modes,
                    "metrics": {},
                    "scores": {"deterministic": {}, "judge": None},
                    "score": None,
                    "minimum_score": minimum,
                    "passed": False,
                    "runs": runs,
                }
            )
            continue
        judged = judge and all(run["scores"]["judge"] for run in runs)
        judge_filtered = [run["content_filtered"] for run in runs if run.get("content_filtered")]
        scores = {
            "deterministic": average([run["scores"]["deterministic"] for run in runs]),
            "judge": average([run["scores"]["judge"] for run in runs]) if judged else None,
        }
        passed = (
            bool(scores["deterministic"])
            and not any(run["forbidden_terms_present"] for run in runs)
            and all(value["score"] >= minimum for value in scores["deterministic"].values())
            # A judge blocked by the provider's filter has no verdict; the deterministic
            # result stands on its own and the judge is reported as filtered, not passed.
            and (not judge or bool(scores["judge"]) or bool(judge_filtered))
            and all(value["score"] >= minimum for value in (scores["judge"] or {}).values())
        )
        deterministic = scores["deterministic"]
        extra = (
            {"judge_status": "content_filtered", "content_filtered": judge_filtered[0]}
            if judge_filtered
            else {}
        )
        results.append(
            {
                "id": case["id"],
                "question": case["question"],
                "execution": "live inference; content scored against the case rubric",
                "status": "scored",
                **modes,
                **extra,
                "metrics": {name: value["score"] for name, value in deterministic.items()},
                "scores": scores,
                "score": round(
                    sum(value["score"] for value in deterministic.values()) / len(deterministic),
                    2,
                )
                if deterministic
                else None,
                "minimum_score": minimum,
                "passed": passed,
                "runs": runs,
            }
        )
    return results


def compare_reports(baseline: dict, report: dict) -> dict:
    """Per-case and per-metric score deltas between two live evaluation reports."""
    from .scoring import METRICS, deltas

    if baseline.get("scoring_version") != report.get("scoring_version"):
        raise ResearchError(
            "The baseline report uses a different scoring version; run a new baseline."
        )
    if baseline.get("data", "synthetic") != report.get("data", "synthetic"):
        raise ResearchError(
            "The baseline and this run use different data (synthetic scenarios or "
            "configured live sources); compare like with like."
        )
    before = {case["id"]: case for case in baseline.get("live_cases", [])}
    after = {case["id"]: case for case in report.get("live_cases", [])}
    if not before:
        raise ResearchError("The baseline report has no live cases; run it with --live.")
    # Judge scores from a different judge (such as the earlier hand-written judge) or
    # SDK version are not equivalent; only deterministic scores are compared then.
    judge_comparable = bool(report.get("judge")) and baseline.get("judge") == report.get("judge")
    scorers = ("deterministic", "judge") if judge_comparable else ("deterministic",)
    cases, improved, regressed, unscored, mode_changed = {}, [], [], [], []
    totals: dict = {}
    for case_id in sorted(before.keys() | after.keys()):
        if case_id in before and case_id in after:
            modes = [
                {
                    json.dumps(run.get("source_modes", {}), sort_keys=True)
                    for run in item.get("runs", [])
                }
                for item in (before[case_id], after[case_id])
            ]
            if modes[0] != modes[1]:
                # Different source modes return different data; a delta would mislead.
                mode_changed.append(case_id)
                unscored.append(case_id)
                continue
        row = {}
        for scorer in scorers:
            old = ((before.get(case_id) or {}).get("scores") or {}).get(scorer) or {}
            new = ((after.get(case_id) or {}).get("scores") or {}).get(scorer) or {}
            changes = deltas(old, new)
            if not changes:
                continue
            row[scorer] = changes
            for metric, change in changes.items():
                totals.setdefault(scorer, {}).setdefault(metric, []).append(change)
                entry = f"{case_id} {scorer} {metric} {change['delta']:+.2f}"
                if change["delta"] >= NOTABLE_DELTA:
                    improved.append(entry)
                elif change["delta"] <= -NOTABLE_DELTA:
                    regressed.append(entry)
        if row:
            cases[case_id] = row
        else:
            unscored.append(case_id)
    overall = {
        scorer: {
            metric: {
                key: round(sum(change[key] for change in values) / len(values), 2)
                for key in ("baseline", "candidate", "delta")
            }
            for metric in METRICS
            if (values := metrics.get(metric))
        }
        for scorer, metrics in totals.items()
    }
    return {
        "baseline_generated_at": baseline.get("generated_at"),
        "notable_delta": NOTABLE_DELTA,
        "overall": overall,
        "cases": cases,
        "improved": improved,
        "regressed": regressed,
        "unscored": unscored,
        "source_modes_changed": mode_changed,
        "content_filtered": sorted(
            case_id
            for case_id in before.keys() | after.keys()
            if any((side.get(case_id) or {}).get("content_filtered") for side in (before, after))
        ),
        "judge_compared": judge_comparable,
        "judge_not_compared": (
            "The baseline and this run were not scored by the same judge and SDK version."
            if not judge_comparable
            and (report.get("judge") or "judge" in (baseline.get("scoring") or ""))
            else None
        ),
    }


def evaluate(
    state_dir: Path,
    live: bool = False,
    *,
    judge: bool = False,
    repeat: int = 1,
    baseline: dict | None = None,
    live_data: bool = False,
) -> dict:
    """Persist measurable controls; live=False never makes an inference call.

    live=True scores synthetic scenarios with every source simulated, whatever the
    environment says; live_data=True scores live-data cases against configured sources.
    """
    if (judge or baseline is not None or repeat != 1 or live_data) and not live:
        raise ResearchError(
            "--judge, --repeat, --baseline and --live-data score live answers; add --live."
        )
    if type(repeat) is not int or not 1 <= repeat <= 5:
        raise ResearchError("--repeat must be 1-5.")
    judge_scorer = None
    if judge:
        from .scoring import judge_identity

        try:
            judge_scorer = judge_identity()
        except ImportError as exc:
            # Fail before any inference is spent rather than reporting every run as failed.
            raise ResearchError(str(exc)) from None
    if live_data:
        # Snapshot configured sources with .env applied, as the CLI does.
        from dotenv import load_dotenv

        load_dotenv(".env", override=False)
    state = Path(state_dir).resolve()
    state.mkdir(parents=True, exist_ok=True)
    definition = _cases()
    control_state = state / "evaluation-control"
    worker_report = control_state / "control-results.json"
    # Isolate source configuration without changing a concurrent application's
    # environment. The worker gets simulated sources, live weather with no location
    # (unavailable) and live ERCOT with no credentials (mock API fallback).
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("RESEARCH_")
        and key
        not in {
            "LLM_API",
            "LLM_API_KEY",
            "LLM_API_KEY_HEADER",
            "LLM_AUTH",
            "LLM_ENDPOINT",
            "LLM_MODEL",
            "LLM_REASONING_EFFORT",
            "LLM_REASONING_MODEL",
            "FOUNDRY_PROJECT_ENDPOINT",
            "AZURE_SEARCH_API_KEY",
        }
    }
    environment["RESEARCH_ERCOT_MODE"] = "live"
    environment["RESEARCH_WEATHER_MODE"] = "live"
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "workshop_lab.research.evaluation",
            "--control-worker",
            str(control_state),
        ],
        env=environment,
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    if completed.returncode:
        raise ResearchError("Research control worker failed; no live-model success is inferred.")
    controls = json.loads(worker_report.read_text(encoding="utf-8"))
    data = "configured" if live_data else "synthetic"
    live_results = []
    if live:
        # Fresh synthetic databases and indexes for every evaluation, removed afterwards.
        with tempfile.TemporaryDirectory(prefix="evaluation-scenarios-", dir=state) as scenarios:
            live_results = asyncio.run(
                _live(
                    state,
                    definition,
                    judge=judge,
                    repeat=repeat,
                    data=data,
                    scenarios=Path(scenarios),
                )
            )
    report = {
        "schema_version": definition["schema_version"],
        "scoring_version": definition["scoring_version"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "control_only": not live,
        "data": data,
        "live_model_verification": (
            "observed"
            if any(
                run.get("precondition", {}).get("genuine_inference")
                for item in live_results
                for run in item["runs"]
            )
            else "not observed"
        ),
        "scoring": (
            None
            if not live
            else "deterministic rubric and azure-ai-evaluation judge"
            if judge
            else "deterministic rubric"
        ),
        "judge": judge_scorer,
        "repeat": repeat,
        "case_definition": definition,
        "controls": controls,
        "live_cases": live_results,
        "passed": sum(item["passed"] for item in [*controls, *live_results]),
        "total": len(controls) + len(live_results),
        "all_passed": all(item["passed"] for item in [*controls, *live_results]),
        "limitations": [
            "Control doubles measure software safeguards, not live-model quality.",
            "Injection controls measure data/SQL boundaries, not semantic model resistance.",
            "Controls use the local document index; Foundry IQ retrieval and cloud "
            "evaluation are not exercised.",
            "Deterministic content scores are lexical and numeric rubric checks, not "
            "semantic understanding; read low-scoring answers before changing the agent.",
            "Synthetic scenarios always use simulated sources and ignore source settings "
            "in the environment; live-data cases use configured sources and check content, "
            "not fixture numbers.",
            "Cases whose source data cannot meet their expectations are flagged "
            "incompatible and not scored; live-data cases are also incompatible when any "
            "source returns simulated or mock evidence.",
            "A case with any failed repeat or precondition reports no aggregate score.",
            "The judge uses azure-ai-evaluation groundedness, relevance and response "
            "completeness evaluators; completeness is judged only for synthetic cases, "
            "whose expected points form a reference answer. Citation and limitation "
            "quality have no built-in evaluator and are scored deterministically only.",
            "Judge scores are compared only with a baseline from the same judge and SDK version.",
        ],
    }
    if baseline is not None:
        report["comparison"] = compare_reports(baseline, report)
    path = state / "research-evaluation.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


_SHORT = {
    "groundedness": "ground",
    "relevance": "relev",
    "response_completeness": "complete",
    "citation_quality": "cite",
    "limitation_quality": "limits",
}


def format_report(report: dict) -> str:
    """Plain-text score table for the terminal; the JSON report has the detail."""
    from .scoring import METRICS

    controls = report.get("controls", [])
    lines = [
        f"Safeguard controls (precondition): "
        f"{sum(item['passed'] for item in controls)}/{len(controls)} passed"
    ]
    if report.get("live_cases"):
        lines.append(f"Data: {report.get('data', 'synthetic')}")
    cases = [item for item in report.get("live_cases", []) if item.get("status") == "scored"]
    header = f"{'case':<28}" + "".join(f"{_SHORT[name]:>10}" for name in METRICS)
    for scorer in ("deterministic", "judge"):
        rows = [item for item in cases if item["scores"].get(scorer)]
        if not rows and not (scorer == "judge" and "judge" in (report.get("scoring") or "")):
            continue
        lines += ["", f"Content scores, {scorer} (1-5):", header + f"{'pass':>8}"]
        for item in cases:
            scores = item["scores"].get(scorer) or {}
            cells = "".join(
                f"{scores[name]['score']:>10.1f}" if name in scores else f"{'-':>10}"
                for name in METRICS
            )
            if scorer == "judge" and item.get("judge_status") == "content_filtered":
                # No verdict exists; the deterministic pass/fail is not the judge's.
                lines.append(
                    f"{item['id']:<28}{cells}{'filtered':>8}  judge blocked by provider "
                    "content filter (not judged)"
                )
                continue
            note = "yes" if item["passed"] else "no"
            # Judge problems belong to the judge table, not the deterministic one.
            failed = [run.get("judge_error") if scorer == "judge" else None for run in item["runs"]]
            failed = [problem for problem in failed if problem]
            lines.append(f"{item['id']:<28}{cells}{note:>8}" + (f"  {failed[0]}" if failed else ""))
    filtered = [
        item for item in report.get("live_cases", []) if item.get("status") == "content_filtered"
    ]
    if filtered:
        lines += ["", "Blocked by provider content filter (not scored):"]
        lines += [
            f"{item['id']:<28}{item['content_filtered']['stage']} call blocked" for item in filtered
        ]
    failed = [item for item in report.get("live_cases", []) if item.get("status") == "failed"]
    if failed:
        lines += ["", "Failed runs (not scored):"]
        for item in failed:
            problems = [
                run.get("error_type")
                or ", ".join(name for name, ok in (run.get("precondition") or {}).items() if not ok)
                for run in item["runs"]
                if not run.get("precondition_passed")
            ]
            lines.append(f"{item['id']:<28}{'; '.join(p for p in problems if p) or 'precondition'}")
    incompatible = [
        item for item in report.get("live_cases", []) if item.get("status") == "incompatible"
    ]
    if incompatible:
        lines += ["", "Incompatible data (not scored):"]
        lines += [f"{item['id']:<28}{'; '.join(item['incompatible'])}" for item in incompatible]
    comparison = report.get("comparison")
    if comparison:
        for scorer, overall in comparison["overall"].items():
            lines += ["", f"Change from baseline, {scorer}:", header]
            for case_id, row in comparison["cases"].items():
                changes = row.get(scorer, {})
                cells = "".join(
                    f"{changes[name]['delta']:>+10.1f}" if name in changes else f"{'-':>10}"
                    for name in METRICS
                )
                lines.append(f"{case_id:<28}{cells}")
            cells = "".join(
                f"{overall[name]['delta']:>+10.2f}" if name in overall else f"{'-':>10}"
                for name in METRICS
            )
            lines.append(f"{'average':<28}{cells}")
        if comparison["regressed"]:
            lines += ["", "Regressed: " + ", ".join(comparison["regressed"])]
        if comparison.get("source_modes_changed"):
            lines += [
                "",
                "Not compared (source modes changed): "
                + ", ".join(comparison["source_modes_changed"]),
            ]
        if comparison.get("judge_not_compared"):
            lines += ["", "Judge scores not compared: " + comparison["judge_not_compared"]]
        if comparison.get("content_filtered"):
            lines += [
                "",
                "Blocked by provider content filter (no delta for the blocked stage): "
                + ", ".join(comparison["content_filtered"]),
            ]
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--control-worker":
        raise SystemExit("Internal evaluation worker requires --control-worker STATE_DIR.")
    directory = Path(sys.argv[2])
    results = _controls(directory, _cases())
    (directory / "control-results.json").write_text(json.dumps(results), encoding="utf-8")
