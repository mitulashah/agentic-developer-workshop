import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from decimal import Decimal

import pytest

from workshop_lab.domain import PositionBook, TradingData
from workshop_lab.engine import Lab
from workshop_lab.models import (
    AccessDenied,
    ApprovalExpired,
    ApprovalMismatch,
    ApprovalRequired,
    InvalidPlan,
    SourceChanged,
    ToolTimeout,
    demo_principal,
)
from workshop_lab.store import Store

SCHEDULER = demo_principal("scheduler")
TRADER = demo_principal("trader")


def propose(lab):
    return lab.store.create_draft(SCHEDULER, "test", lab.assess("POS-GAS-1001", SCHEDULER))


def test_named_human_authorization_submits_both_legs_and_leaves_inventory_unmoved(lab):
    draft = propose(lab)
    receipt = lab.authorize_and_submit(draft.id, draft.fingerprint, TRADER)
    snapshot = lab.snapshot("POS-GAS-1001", SCHEDULER)
    assert receipt.authorized_by == "trader"
    assert receipt.fingerprint == draft.fingerprint
    assert snapshot.nomination.delivery_quantity == Decimal("67000")
    assert snapshot.nomination.storage_quantity == Decimal("15000")
    assert snapshot.storage.inventory == Decimal("40000")
    current = lab.assess("POS-GAS-1001", SCHEDULER)
    assert current.physical_imbalance == "0" and current.commodity_long == "15000"
    assert not current.findings
    assert lab.store.show_draft(draft.id, SCHEDULER).status == "SUBMITTED"
    assert lab.store.submission_count() == 1


def test_model_requester_is_not_human_authorization_and_analyst_cannot_commit(lab):
    draft = propose(lab)
    with pytest.raises(ApprovalRequired):
        lab.execute(draft.id, SCHEDULER)
    own = lab.store.create_draft(
        demo_principal("analyst"), "test", lab.assess("POS-GAS-1001", SCHEDULER)
    )
    with pytest.raises(AccessDenied):
        lab.authorize_and_submit(own.id, own.fingerprint, demo_principal("analyst"))
    with pytest.raises(AccessDenied):
        lab.store.show_draft(draft.id, demo_principal("other_desk"))
    assert lab.store.submission_count() == 0
    assert (
        lab.authorize_and_submit(draft.id, draft.fingerprint, SCHEDULER).authorized_by
        == "scheduler"
    )


def test_fingerprint_and_any_payload_tampering_invalidates_consent(lab):
    draft = propose(lab)
    with pytest.raises(ApprovalMismatch):
        lab.authorize_and_submit(draft.id, "wrong", TRADER)
    payload = json.dumps(replace(draft.payload, delivery_to="1").__dict__)
    lab.store.connection.execute(
        "UPDATE position_drafts SET payload_json=? WHERE id=?", (payload, draft.id)
    )
    with pytest.raises(ApprovalMismatch):
        lab.store.show_draft(draft.id, TRADER)
    with pytest.raises(ApprovalMismatch):
        lab.store.list_drafts(TRADER)
    assert lab.store.submission_count() == 0


@pytest.mark.parametrize("source", ["forecast", "capacity", "confirmation", "nomination", "policy"])
def test_fresh_source_versions_are_revalidated_at_submission(lab, source):
    draft = propose(lab)
    lab.store.approve(draft.id, draft.fingerprint, TRADER)
    data = lab.knowledge.book.data.model_dump(mode="json")
    data["positions"][0][source]["version"] = "changed"
    lab.knowledge.book = PositionBook(TradingData.model_validate(data))
    with pytest.raises(SourceChanged):
        lab.execute(draft.id, TRADER)
    assert lab.store.submission_count() == 0
    assert lab.snapshot("POS-GAS-1001", SCHEDULER).nomination.delivery_quantity == 82000


def test_expiry_boundary_and_simulation_clock_survive_restart(lab):
    draft = propose(lab)
    lab.store.approve(draft.id, draft.fingerprint, TRADER)
    start = lab.store.demo_now(lab.knowledge.book.data.simulated_start)
    original = lab.store.clock()
    lab.store.clock = lambda: original + 900
    with pytest.raises(ApprovalExpired):
        lab.execute(draft.id, TRADER)
    with closing(Store(lab.store.path, clock=lab.store.clock)) as reopened:
        assert (
            reopened.demo_now(lab.knowledge.book.data.simulated_start) - start
        ).total_seconds() >= 900
    assert lab.store.submission_count() == 0


def test_evidence_can_go_stale_within_the_authorization_window(lab):
    data = lab.knowledge.book.data.model_dump(mode="json")
    data["positions"][0]["nomination"]["observed_at"] = "2027-01-14T14:20:00Z"
    lab.knowledge.book = PositionBook(TradingData.model_validate(data))
    draft = propose(lab)
    lab.store.approve(draft.id, draft.fingerprint, TRADER)
    original = lab.store.clock()
    lab.store.clock = lambda: original + 360
    with pytest.raises(InvalidPlan, match="STALE_SOURCE"):
        lab.execute(draft.id, TRADER)
    assert lab.store.submission_count() == 0
    assert lab.snapshot("POS-GAS-1001", SCHEDULER).nomination.delivery_quantity == 82000


def test_rejection_and_modification_are_real_decisions_not_approval_reuse(lab):
    draft = propose(lab)
    lab.store.approve(draft.id, draft.fingerprint, TRADER)
    modified = lab.modify(draft.id, draft.fingerprint, TRADER, Decimal("68000"))
    assert (
        modified.payload.storage_to == "14000"
        and modified.payload.residual_physical_imbalance == "1000"
    )
    assert modified.status == "PROPOSED" and modified.approver is None
    assert modified.fingerprint != draft.fingerprint
    assert lab.store.show_draft(draft.id, TRADER).status == "SUPERSEDED"
    with pytest.raises(ApprovalRequired):
        lab.execute(draft.id, TRADER)
    rejected = lab.store.reject(modified.id, modified.fingerprint, TRADER, "Do not use this route.")
    assert rejected.status == "REJECTED" and rejected.decision_reason == "Do not use this route."
    with pytest.raises(ApprovalRequired):
        lab.execute(modified.id, TRADER)
    assert lab.store.submission_count() == 0


def test_lost_response_is_durable_and_same_id_recovery_ignores_expired_sources(lab):
    draft = propose(lab)
    with pytest.raises(ToolTimeout, match="SAME draft ID"):
        lab.authorize_and_submit(draft.id, draft.fingerprint, TRADER, simulate_lost_response=True)
    assert lab.store.submission_count() == 1
    lab.store.clock = lambda: draft.expires_at + 10000
    with closing(Store(lab.store.path, clock=lab.store.clock)) as reopened:
        runtime = Lab(reopened, lab.telemetry, lab.knowledge)
        first = runtime.execute(draft.id, TRADER)
        second = runtime.execute(draft.id, SCHEDULER)
        assert first == second and reopened.submission_count() == 1


def test_concurrent_recovery_and_competing_drafts_do_not_duplicate_or_overwrite(lab):
    draft = propose(lab)
    competing = propose(lab)
    lab.store.approve(draft.id, draft.fingerprint, TRADER)
    lab.store.approve(competing.id, competing.fingerprint, TRADER)

    def submit():
        with closing(Store(lab.store.path)) as store:
            return Lab(store, lab.telemetry, lab.knowledge).execute(draft.id, TRADER).id

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(lambda _: submit(), range(2)))
    assert ids[0] == ids[1] and lab.store.submission_count() == 1
    with pytest.raises(SourceChanged):
        lab.execute(competing.id, TRADER)
    assert lab.store.submission_count() == 1


def test_gateway_write_and_audit_receipt_rollback_together_on_failure(lab):
    draft = propose(lab)
    lab.store.approve(draft.id, draft.fingerprint, TRADER)
    lab.store.connection.execute(
        "CREATE TRIGGER fail_receipt BEFORE INSERT ON submissions "
        "BEGIN SELECT RAISE(ABORT, 'synthetic receipt write failure'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        lab.execute(draft.id, TRADER)
    assert lab.store.submission_count() == 0
    assert lab.snapshot("POS-GAS-1001", SCHEDULER).nomination.delivery_quantity == 82000
    assert lab.store.show_draft(draft.id, SCHEDULER).status == "APPROVED"


def test_legacy_database_is_refused_without_changing_it(tmp_path):
    from workshop_lab.models import ConfigurationError

    path = tmp_path / "supply-trading.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE drafts(id TEXT)")
        connection.execute("INSERT INTO drafts VALUES ('old')")
    before = path.read_bytes()
    with pytest.raises(ConfigurationError, match="Previous state has not been modified"):
        Store(path)
    assert path.read_bytes() == before
