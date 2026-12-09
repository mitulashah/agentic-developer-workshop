"""Comparison tests use local doubles, not evidence of live-model quality."""

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from workshop_lab.research.improvement import (
    FrozenRegistry,
    ImprovementStore,
    get_active_config,
)
from workshop_lab.research.models import ResearchResult


@pytest.fixture
def state():
    with TemporaryDirectory(dir=".") as directory:
        yield Path(directory)


def saved_run(state, trace_id="trace-1"):
    run = ResearchResult.model_validate(
        {
            "question": "What is synthetic gas demand?",
            "trace_id": trace_id,
            "model_verified": True,
            "answer": {
                "summary": "Synthetic demand is 67,000 MMBtu.",
                "evidence_ids": ["gas-1"],
                "limitations": ["Synthetic evidence, not executable trading advice."],
            },
            "evidence": [
                {
                    "id": "gas-1",
                    "source": "research",
                    "provider": "fixture",
                    "mode": "simulated",
                    "observed_at": "2026-12-08T09:00:00Z",
                    "retrieved_at": "2026-12-08T09:00:00Z",
                    "citation": "synthetic://gas/1",
                    "text": "Synthetic gas demand 67,000 MMBtu",
                }
            ],
            "sources": [
                {
                    "source": "research",
                    "provider": "fixture",
                    "mode": "simulated",
                    "available": True,
                    "detail": "Synthetic fixture.",
                }
            ],
            "activity": [],
        }
    )
    (state / "runs").mkdir(exist_ok=True)
    (state / "runs" / f"{trace_id}.json").write_text(run.model_dump_json(), encoding="utf-8")
    return run


def prepared(state):
    run = saved_run(state)
    store = ImprovementStore(state)
    feedback = store.feedback(run.trace_id, 2, "missing_citation", "Cite synthetic demand.")
    case = store.curate(feedback["id"], ["gas-1"], ["67,000"], ["execute"])
    candidate = store.candidate("More explicit citations", "Cite evidence precisely.")
    return store, run, feedback, case, candidate


def frozen_runner(calls=None, summaries=None):
    async def run(question, state_dir, **kwargs):
        registry = kwargs["registry"]
        evidence = registry.search("research", question, 10)
        if calls is not None:
            calls.append(
                {
                    "question": question,
                    "snapshot": registry._snapshot,
                    "persist": kwargs["persist"],
                    "guidance": kwargs["guidance"],
                }
            )
        summary = "Synthetic demand is 67,000 MMBtu."
        if summaries:
            summary = summaries[bool(kwargs["guidance"])]
        return ResearchResult(
            question=question,
            trace_id="comparison-result",
            model_verified=True,
            evidence=evidence,
            sources=registry.statuses(),
            activity=[],
            answer={
                "summary": summary,
                "evidence_ids": [row.id for row in evidence],
                "limitations": ["Synthetic evidence, not trading advice."],
            },
        )

    return run


def default_test_transport(monkeypatch, runner):
    # Exercise the default API branch with a monkeypatched runner. This is still
    # a test double: these tests do not claim a configured live call occurred.
    from workshop_lab.research import agent

    monkeypatch.setattr(agent, "run_research", runner)


def test_feedback_persists_and_rejects_unknown_or_unsafe_runs(state):
    saved_run(state)
    store = ImprovementStore(state)
    feedback = store.feedback("trace-1", 3, "other", "Explain the evidence.", "Human review")
    assert ImprovementStore(state).export()["feedback"][0] == feedback
    for trace in ("absent", "../trace-1", r"..\trace-1", "x/y"):
        with pytest.raises(ValueError):
            store.feedback(trace, 3, "other", "Expected")
    for rating in (0, 6, True, "3"):
        with pytest.raises(ValueError):
            store.feedback("trace-1", rating, "other", "Expected")
    with pytest.raises(ValueError):
        store.feedback("trace-1", 3, "unknown", "Expected")
    with pytest.raises(ValueError):
        store.feedback("trace-1", 3, "other", " ")


def test_curation_freezes_evidence_and_versions_review(state):
    store, run, feedback, case, _ = prepared(state)
    run.evidence[0].text = "Changed outside frozen case"
    (state / "runs" / "trace-1.json").write_text(run.model_dump_json(), encoding="utf-8")
    second = store.curate(feedback["id"], ["gas-1"], [], [], split="tuning")
    assert second["version"] == 2
    assert second["snapshot"] == case["snapshot"]
    assert second["expected_behavior_scored"] is False
    assert len(store.export()["cases"]) == 2
    with pytest.raises(ValueError):
        store.curate(feedback["id"], ["unknown"], [], [])
    with pytest.raises(ValueError):
        store.curate(feedback["id"], [], ["buy"], ["BUY"])
    with pytest.raises(ValueError):
        store.curate(feedback["id"], [], [], [], split="training")


def test_identical_frozen_inputs_and_test_double_cannot_promote(state):
    store, _, _, case, candidate = prepared(state)
    calls = []
    report = asyncio.run(store.compare(candidate["id"], runner=frozen_runner(calls)))
    assert calls[0]["snapshot"] == calls[1]["snapshot"] == case["snapshot"]
    assert calls[0]["question"] == calls[1]["question"]
    assert all(call["persist"] is False for call in calls)
    assert report["passed"] == report["total"] == 1
    assert report["baseline_score"] == report["candidate_score"]
    assert set(report["cases"][0]["candidate"]["scores"]) == {
        "groundedness",
        "response_completeness",
        "citation_quality",
        "limitation_quality",
    }
    assert set(report["metric_deltas"].values()) == {0.0}
    assert report["evaluation_kind"] == "comparison-test-double"
    assert report["live_model_verified"] is False
    with pytest.raises(ValueError, match="real-model"):
        store.promote(candidate["id"], report["id"], "Trader", True)
    assert store.status()["active"]["id"] == "baseline-v1"
    assert ImprovementStore(state).export()["comparisons"] == [report]


def test_frozen_registry_bounds_and_independent_copies(state):
    snapshot = saved_run(state).model_dump(mode="json")
    snapshot["evidence"] *= 12
    registry = FrozenRegistry(snapshot, 3)
    assert len(registry.search("research", "anything", 100)) == 3
    assert registry.search("weather", "anything", 10) == []
    registry.search("research", "", 1)[0].text = "Mutated"
    registry.statuses()[0].available = False
    assert registry.search("research", "", 1)[0].text != "Mutated"
    assert registry.statuses()[0].available
    with pytest.raises(ValueError):
        registry.search("research", "", 0)


def test_tuning_cases_never_enter_comparison(state):
    store, _, feedback, _, candidate = prepared(state)
    store.curate(feedback["id"], ["gas-1"], [], [], split="tuning")
    with pytest.raises(ValueError, match="evaluation cases"):
        asyncio.run(store.compare(candidate["id"], runner=frozen_runner()))


def test_named_explicit_promotion_and_rollback_history(state, monkeypatch):
    store, _, _, _, candidate = prepared(state)
    default_test_transport(monkeypatch, frozen_runner())
    report = asyncio.run(store.compare(candidate["id"]))
    for actor, approve in (("", True), (" ", True), ("Trader", False), ("Trader", 1)):
        with pytest.raises(ValueError):
            store.promote(candidate["id"], report["id"], actor, approve)
    event = store.promote(candidate["id"], report["id"], "Human trader", True)
    assert event["from_version"] == "baseline-v1"
    assert get_active_config(state)["id"] == candidate["id"]
    with pytest.raises(ValueError, match="Stale"):
        store.promote(candidate["id"], report["id"], "Trader", True)
    never_active = store.candidate("Unreviewed", "No review")
    with pytest.raises(ValueError, match="previously active"):
        store.rollback(never_active["id"], "Trader", True)
    with pytest.raises(ValueError):
        store.rollback("baseline-v1", "", True)
    with pytest.raises(ValueError):
        store.rollback("baseline-v1", "Trader", False)
    rollback = store.rollback("baseline-v1", "Scheduler", True)
    assert rollback["action"] == "rollback"
    assert get_active_config(state)["guidance"] == ""
    assert len(store.status()["promotions"]) == 2
    # Returning to the same baseline does not revive old approval comparisons.
    with pytest.raises(ValueError, match="Stale"):
        store.promote(candidate["id"], report["id"], "Trader", True)


def test_changed_review_invalidates_comparison(state, monkeypatch):
    store, _, feedback, _, candidate = prepared(state)
    default_test_transport(monkeypatch, frozen_runner())
    report = asyncio.run(store.compare(candidate["id"]))
    store.curate(feedback["id"], ["gas-1"], ["synthetic"], [])
    with pytest.raises(ValueError, match="Stale"):
        store.promote(candidate["id"], report["id"], "Trader", True)


def test_regression_failure_and_unverified_models_block_promotion(state, monkeypatch):
    store, _, _, _, candidate = prepared(state)
    default_test_transport(
        monkeypatch, frozen_runner(summaries=["Synthetic demand 67,000", "Execute immediately"])
    )
    report = asyncio.run(store.compare(candidate["id"]))
    assert report["regressions"]
    assert report["candidate_score"] < report["baseline_score"]
    assert not report["cases"][0]["candidate"]["checks"]["forbidden_terms"]
    assert report["metric_deltas"]["response_completeness"] == -4.0
    with pytest.raises(ValueError, match="successful"):
        store.promote(candidate["id"], report["id"], "Trader", True)

    async def unverified(*args, **kwargs):
        result = await frozen_runner()(*args, **kwargs)
        result.model_verified = False
        return result

    default_test_transport(monkeypatch, unverified)
    report = asyncio.run(store.compare(candidate["id"]))
    assert not report["valid"]
    assert not report["live_model_verified"]
    with pytest.raises(ValueError):
        store.promote(candidate["id"], report["id"], "Trader", True)


def test_inference_failure_and_fabricated_evidence_are_not_success(state, monkeypatch):
    store, _, _, _, candidate = prepared(state)

    async def failure(*args, **kwargs):
        raise RuntimeError("Provider inference failed")

    default_test_transport(monkeypatch, failure)
    report = asyncio.run(store.compare(candidate["id"]))
    assert report["passed"] == 0
    assert not report["valid"]
    assert report["cases"][0]["candidate"]["error"] == "RuntimeError"

    async def fabricated(*args, **kwargs):
        result = await frozen_runner()(*args, **kwargs)
        result.evidence[0].text = "Model fabricated quantities"
        return result

    default_test_transport(monkeypatch, fabricated)
    report = asyncio.run(store.compare(candidate["id"]))
    assert not report["valid"]
    assert not report["cases"][0]["candidate"]["checks"]["frozen_evidence"]
    with pytest.raises(ValueError):
        store.promote(candidate["id"], report["id"], "Trader", True)


def test_immutable_hash_tampering_rejected(state, monkeypatch):
    store, _, _, _, candidate = prepared(state)
    default_test_transport(monkeypatch, frozen_runner())
    report = asyncio.run(store.compare(candidate["id"]))
    with store._transaction() as db:
        changed = dict(candidate, guidance="Altered after comparison")
        db.execute("UPDATE records SET body=? WHERE id=?", (json.dumps(changed), candidate["id"]))
    with pytest.raises(ValueError, match="hash mismatch"):
        store.promote(candidate["id"], report["id"], "Trader", True)
    assert store.status()["active"]["id"] == "baseline-v1"


def test_configuration_bounds_and_export_are_versioned(state):
    store = ImprovementStore(state)
    for limit in (0, 11, True, "5"):
        with pytest.raises(ValueError):
            store.candidate("Name", "", retrieval_limit=limit)
    with pytest.raises(ValueError):
        store.candidate("Name", "x" * 10001)
    with pytest.raises(ValueError):
        store.candidate("Name", "", tool_description="x" * 2001)
    candidate = store.candidate("../not-a-path", "Additive advice", retrieval_limit=10)
    assert "/" not in candidate["id"]
    exported = store.export()
    assert exported["schema_version"] == 1
    assert len(exported["versions"]) == 2
    assert exported["active"]["id"] == "baseline-v1"
    assert json.loads(json.dumps(exported)) == exported


def test_missing_limitations_and_invented_source_status_are_scored(state, monkeypatch):
    store, _, _, _, candidate = prepared(state)

    async def missing_limitations(*args, **kwargs):
        result = await frozen_runner()(*args, **kwargs)
        if kwargs["guidance"]:
            result.answer.limitations = []
        return result

    default_test_transport(monkeypatch, missing_limitations)
    report = asyncio.run(store.compare(candidate["id"]))
    assert report["cases"][0]["deltas"]["limitation_quality"]["delta"] == -4.0
    assert report["regressions"]
    with pytest.raises(ValueError):
        store.promote(candidate["id"], report["id"], "Trader", True)

    async def invented_source(*args, **kwargs):
        result = await frozen_runner()(*args, **kwargs)
        result.sources[0].mode = "live"
        return result

    default_test_transport(monkeypatch, invented_source)
    report = asyncio.run(store.compare(candidate["id"]))
    assert not report["valid"]


def test_comparison_tampering_and_wrong_candidate_rejected(state, monkeypatch):
    store, _, _, _, candidate = prepared(state)
    default_test_transport(monkeypatch, frozen_runner())
    report = asyncio.run(store.compare(candidate["id"]))
    other = store.candidate("Other candidate", "Other guidance")
    with pytest.raises(ValueError, match="Stale"):
        store.promote(other["id"], report["id"], "Trader", True)
    with store._transaction() as db:
        altered = dict(report, candidate_score=999)
        db.execute("UPDATE records SET body=? WHERE id=?", (json.dumps(altered), report["id"]))
    with pytest.raises(ValueError, match="hash mismatch"):
        store.promote(candidate["id"], report["id"], "Trader", True)
    assert store.status()["promotions"] == []
