import asyncio
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from workshop_lab.engine import ControlPlanner, Lab
from workshop_lab.evaluation import CASES, propose
from workshop_lab.models import (
    AccessDenied,
    ApprovalMismatch,
    ConfigurationError,
    Principal,
    Request,
    demo_principal,
)
from workshop_lab.store import Store
from workshop_lab.telemetry import Telemetry


@pytest.mark.parametrize("identifier,check", CASES, ids=[name for name, _ in CASES])
def test_control_cases(lab, identifier, check):
    check(lab)


def test_concurrent_execution_is_durable_and_idempotent(lab):
    trader = demo_principal("trader")
    draft = propose(lab)
    lab.store.approve(draft.id, draft.fingerprint, demo_principal("reviewer"))

    def execute_in_another_connection():
        store = Store(lab.store.path)
        try:
            return Lab(store, lab.telemetry).execute(draft.id, trader)
        finally:
            store.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        cases = list(pool.map(lambda _: execute_in_another_connection(), range(2)))
    assert cases[0] == cases[1]
    assert lab.store.case_count() == 1
    assert lab.store.show_draft(draft.id, trader).status == "EXECUTED"
    with pytest.raises(AccessDenied):
        lab.execute(draft.id, Principal("trader", frozenset()))


def test_self_approval_and_other_owner_execution_are_denied(lab):
    reviewer = demo_principal("reviewer")
    draft = propose(lab, reviewer)
    with pytest.raises(AccessDenied):
        lab.store.approve(draft.id, draft.fingerprint, reviewer)
    with pytest.raises(AccessDenied):
        lab.execute(draft.id, demo_principal("trader"))
    assert lab.store.case_count() == 0


def test_history_expires_and_only_latest_two_turns_are_loaded(lab):
    trader = demo_principal("trader")
    lab.store.clock = lambda: 1000
    for index in range(4):
        lab.store.remember(trader, "one", f"question-{index}", f"answer-{index}")
    assert lab.store.history(trader, "one") == [
        {"role": "user", "text": "question-2"},
        {"role": "assistant", "text": "answer-2"},
        {"role": "user", "text": "question-3"},
        {"role": "assistant", "text": "answer-3"},
    ]
    lab.store.clock = lambda: 4600
    assert lab.store.history(trader, "one") == []


def test_live_request_cannot_use_the_control_test_double(lab):
    with pytest.raises(ConfigurationError):
        asyncio.run(
            lab.run(Request(demo_principal("trader"), "one", "Review CARGO-1001", mode="live"))
        )
    assert not lab.store.history(demo_principal("trader"), "one")


def test_queue_and_saved_cases_are_desk_and_owner_scoped(lab):
    trader = demo_principal("trader")
    scheduler = demo_principal("scheduler")
    reviewer = demo_principal("reviewer")
    products = demo_principal("products")
    draft = lab.store.create_draft(
        trader, "queue-test", lab.knowledge.book.assess("CARGO-1001", trader), "POL-CRUDE-REVIEW"
    )
    other = lab.store.create_draft(
        scheduler,
        "queue-test",
        lab.knowledge.book.assess("CARGO-1001", scheduler),
        "POL-CRUDE-REVIEW",
    )
    assert lab.store.list_drafts(trader) == (draft,)
    assert set(item.id for item in lab.store.list_drafts(reviewer)) == {draft.id, other.id}
    assert not lab.store.list_drafts(products)
    with pytest.raises(AccessDenied):
        lab.store.list_drafts(demo_principal("guest"))
    lab.store.approve(draft.id, draft.fingerprint, reviewer)
    case = lab.execute(draft.id, trader)
    assert lab.store.list_cases(trader) == (case,)
    assert lab.store.list_cases(reviewer) == (case,)
    assert not lab.store.list_cases(scheduler) and not lab.store.list_cases(products)


def test_queue_detects_tampered_review_parameters(lab):
    principal = demo_principal("trader")
    draft = lab.store.create_draft(
        principal,
        "queue-test",
        lab.knowledge.book.assess("CARGO-1001", principal),
        "POL-CRUDE-REVIEW",
    )
    lab.store.connection.execute("UPDATE drafts SET summary = 'changed' WHERE id = ?", (draft.id,))
    with pytest.raises(ApprovalMismatch):
        lab.store.list_drafts(principal)


def test_trace_correlates_workflow_without_recording_prompts(lab, tmp_path):
    question = "Review CARGO-1001 synthetic-sensitive-marker"
    asyncio.run(lab.run(Request(demo_principal("trader"), "one", question, mode="control")))
    text = (tmp_path / "traces.jsonl").read_text(encoding="utf-8")
    spans = [json.loads(line) for line in text.splitlines()]
    root = next(span for span in spans if span["name"] == "lab.run")
    assert {"knowledge.search", "cargo.reconcile", "agent.plan", "application.validate"}.issubset(
        {span["name"] for span in spans}
    )
    assert all(span["trace_id"] == root["trace_id"] for span in spans)
    assert all(span["parent_span_id"] == root["span_id"] for span in spans if span is not root)
    assert "synthetic-sensitive-marker" not in text
    assert "CARGO-1001" not in text


def test_trace_write_failure_is_reported_not_silently_ignored(tmp_path):
    telemetry = Telemetry(tmp_path / "trace.jsonl")
    store = Store(tmp_path / "lab.sqlite")
    telemetry.exporter.path = tmp_path
    try:
        asyncio.run(
            Lab(store, telemetry, planner=ControlPlanner()).run(
                Request(demo_principal("trader"), "one", "Review CARGO-1001", mode="control")
            )
        )
        with pytest.raises(OSError, match="Trace persistence failed"):
            telemetry.close()
    finally:
        store.close()
