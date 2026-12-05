import pytest

from workshop_lab.models import ApprovalMismatch, demo_principal


def test_parameters_cannot_change_after_approval_without_invalidating_it(lab):
    alice = demo_principal("alice")
    draft = lab.store.create_draft(alice, "session", "VPN support", "KB-VPN")
    lab.store.approve(draft.id, draft.fingerprint, demo_principal("bob"))
    lab.store.connection.execute(
        "UPDATE drafts SET summary = ? WHERE id = ?", ("Different request", draft.id)
    )
    with pytest.raises(ApprovalMismatch, match="parameters changed"):
        lab.store.execute(draft.id, alice)
    assert lab.store.ticket_count() == 0
