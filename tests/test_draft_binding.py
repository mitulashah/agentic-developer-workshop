import json
import sqlite3
from dataclasses import replace
from decimal import Decimal

import pytest

from workshop_lab.domain import CargoBook
from workshop_lab.evaluation import propose
from workshop_lab.knowledge import DOCUMENTS, Knowledge
from workshop_lab.models import (
    AccessDenied,
    ApprovalMismatch,
    ConfigurationError,
    Principal,
    demo_principal,
)
from workshop_lab.store import Store


@pytest.mark.parametrize("field", ["summary", "assessment_json"])
def test_parameters_cannot_change_after_approval_without_invalidating_it(lab, field):
    trader = demo_principal("trader")
    draft = propose(lab)
    lab.store.approve(draft.id, draft.fingerprint, demo_principal("reviewer"))
    if field == "summary":
        changed = "Different cargo review"
    else:
        assessment = json.loads(
            lab.store.connection.execute(
                "SELECT assessment_json FROM drafts WHERE id = ?", (draft.id,)
            ).fetchone()[0]
        )
        assessment["findings"][0]["observed"] = "2027-01-15"
        changed = json.dumps(assessment)
    lab.store.connection.execute(f"UPDATE drafts SET {field} = ? WHERE id = ?", (changed, draft.id))
    with pytest.raises(ApprovalMismatch, match="parameters changed"):
        lab.execute(draft.id, trader)
    assert lab.store.case_count() == 0


def test_approver_role_does_not_cross_desk_boundaries(lab):
    draft = propose(lab)
    other_desk = Principal("products-reviewer", frozenset({"products", "approver"}))
    with pytest.raises(AccessDenied):
        lab.store.show_draft(draft.id, other_desk)
    with pytest.raises(AccessDenied):
        lab.store.approve(draft.id, draft.fingerprint, other_desk)


def test_completed_retry_recovers_original_case_after_expiry_and_source_change(lab):
    draft = propose(lab)
    reviewer = demo_principal("reviewer")
    trader = demo_principal("trader")
    lab.store.approve(draft.id, draft.fingerprint, reviewer)
    first = lab.execute(draft.id, trader)
    lab.store.clock = lambda: draft.expires_at
    data = lab.knowledge.book.data
    nominations = tuple(
        item.model_copy(update={"quantity": Decimal("105000")})
        if item.cargo_id == "CARGO-1001"
        else item
        for item in data.nominations
    )
    lab.knowledge.book = CargoBook(data.model_copy(update={"nominations": nominations}))
    assert lab.execute(draft.id, trader) == first
    assert lab.store.case_count() == 1


def test_revoked_policy_cannot_record_a_new_case(lab):
    draft = propose(lab)
    lab.store.approve(draft.id, draft.fingerprint, demo_principal("reviewer"))
    lab.knowledge = Knowledge(tuple(replace(item, permits_exception=False) for item in DOCUMENTS))
    with pytest.raises(AccessDenied, match="current desk policy"):
        lab.execute(draft.id, demo_principal("trader"))
    assert lab.store.case_count() == 0


def test_legacy_database_is_rejected_without_modifying_it(tmp_path):
    path = tmp_path / "lab.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE drafts (id TEXT PRIMARY KEY, summary TEXT)")
        connection.execute("INSERT INTO drafts VALUES ('old', 'previous workshop state')")
    with pytest.raises(ConfigurationError, match="older workshop database"):
        Store(path)
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT * FROM drafts").fetchall() == [
            ("old", "previous workshop state")
        ]
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall() == [("drafts",)]
