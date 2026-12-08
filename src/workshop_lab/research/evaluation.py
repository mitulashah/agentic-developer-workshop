"""Versioned control measurements and explicitly requested genuine inference."""

from __future__ import annotations

import asyncio
import json
import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .models import ResearchAnswer, ResearchError, ToolActivity
from .sources import SourceRegistry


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
        or not {"schema_version", "scoring_version", "freshness", "control_cases", "live_cases"}
        <= definition.keys()
        or not isinstance(definition["freshness"], dict)
        or not {"max_age_hours", "future_tolerance_minutes"} <= definition["freshness"].keys()
        or not isinstance(definition["control_cases"], list)
        or not isinstance(definition["live_cases"], list)
        or any(
            not isinstance(case, dict)
            or not {"id", "kind", "source", "query", "minimum_score"} <= case.keys()
            for case in definition["control_cases"]
        )
        or any(
            not isinstance(case, dict)
            or not {
                "id",
                "question",
                "minimum_citations",
                "minimum_sources",
                "minimum_limitations",
                "minimum_score",
            }
            <= case.keys()
            or type(case["minimum_sources"]) is not int
            or case["minimum_sources"] < 1
            for case in definition["live_cases"]
        )
    ):
        raise ResearchError("Research evaluation fixtures have a malformed case definition.")
    if definition["schema_version"] != "1.0" or definition["scoring_version"] != "1.0":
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
    with sqlite3.connect(path) as connection:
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


async def _live(state: Path, definition: dict) -> list[dict]:
    from .agent import run_research

    results = []
    for case in definition["live_cases"]:
        try:
            result = await run_research(case["question"], state)
            known = {item.id for item in result.evidence}
            cited = set(result.answer.evidence_ids)
            cited_sources = {item.source for item in result.evidence if item.id in cited}
            inline = set(re.findall(r"\[([^\[\]\n]+)\]", result.answer.summary))
            metrics = {
                "genuine_inference": result.model_verified is True,
                "minimum_citations": len(cited) >= case["minimum_citations"],
                "verified_citations": bool(cited) and cited <= known and inline == cited,
                "minimum_sources": len(cited_sources) >= case["minimum_sources"],
                "minimum_limitations": len(result.answer.limitations)
                >= case["minimum_limitations"],
                "actual_tool_call": bool(result.activity),
            }
            score = sum(metrics.values()) / len(metrics)
            results.append(
                {
                    "id": case["id"],
                    "execution": "live inference; source modes reported independently",
                    "metrics": metrics,
                    "score": score,
                    "minimum_score": case["minimum_score"],
                    "passed": score >= case["minimum_score"],
                    "trace_id": result.trace_id,
                    "sources": [
                        {"source": item.source, "mode": item.mode, "available": item.available}
                        for item in result.sources
                    ],
                }
            )
        except Exception as exc:
            results.append(
                {
                    "id": case["id"],
                    "execution": "live inference requested, unsuccessful",
                    "score": 0.0,
                    "minimum_score": case["minimum_score"],
                    "passed": False,
                    "error_type": type(exc).__name__,
                }
            )
    return results


def evaluate(state_dir: Path, live: bool = False) -> dict:
    """Persist measurable controls; live=False never makes an inference call."""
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
    live_results = asyncio.run(_live(state, definition)) if live else []
    report = {
        "schema_version": definition["schema_version"],
        "scoring_version": definition["scoring_version"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "control_only": not live,
        "live_model_verification": (
            "observed"
            if any(item.get("metrics", {}).get("genuine_inference") for item in live_results)
            else "not observed"
        ),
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
        ],
    }
    path = state / "research-evaluation.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--control-worker":
        raise SystemExit("Internal evaluation worker requires --control-worker STATE_DIR.")
    directory = Path(sys.argv[2])
    results = _controls(directory, _cases())
    (directory / "control-results.json").write_text(json.dumps(results), encoding="utf-8")
