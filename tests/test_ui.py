from contextlib import closing
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

from workshop_lab import ui
from workshop_lab.domain import PositionBook
from workshop_lab.models import demo_principal
from workshop_lab.store import Store


@pytest.fixture
def app(tmp_path, monkeypatch, llm_transport):
    monkeypatch.setenv("WORKSHOP_LAB_STATE_DIR", str(tmp_path))
    monkeypatch.delenv("WORKSHOP_LAB_BOOK", raising=False)
    return AppTest.from_file(str(Path(ui.__file__)), default_timeout=20)


def button(app, label):
    return next(item for item in app.button if item.label == label)


def consent(app):
    return next(item for item in app.checkbox if item.key.startswith("reviewed:"))


def test_ui_prepares_exact_transaction_and_human_authorization_submits_without_rekeying(
    app,
    tmp_path,
    llm_transport,
):
    app.run()
    assert not app.exception
    button(app, "Prepare action").click().run()
    assert not app.exception and button(app, "Approve submission").disabled
    with closing(Store(tmp_path / "position.sqlite")) as store:
        draft = store.list_drafts(demo_principal("scheduler"))[0]
        assert draft.payload.delivery_to == "67000" and draft.payload.storage_to == "15000"
        assert store.submission_count() == 0
    consent(app).check().run()
    button(app, "Approve submission").click().run()
    assert not app.exception and button(app, "Approve submission").disabled
    with closing(Store(tmp_path / "position.sqlite")) as store:
        receipt = store.list_submissions(demo_principal("scheduler"))[0]
        assert store.submission_count() == 1 and receipt.authorized_by == "scheduler"
    button(app, "Recover submission").click().run()
    app.run()
    with closing(Store(tmp_path / "position.sqlite")) as store:
        assert store.submission_count() == 1
        assert store.list_submissions(demo_principal("scheduler")) == (receipt,)
    assert len(llm_transport["requests"]) == 2


def test_persona_consent_results_and_other_desk_data_remain_separate(app, tmp_path):
    app.run()
    button(app, "Prepare action").click().run()
    consent(app).check().run()
    app.selectbox(key="persona").select("trader").run()
    assert not consent(app).value and button(app, "Approve submission").disabled
    consent(app).check().run()
    button(app, "Approve submission").click().run()
    with closing(Store(tmp_path / "position.sqlite")) as store:
        assert store.list_submissions(demo_principal("trader"))[0].authorized_by == "trader"
    app.selectbox(key="persona").select("other_desk").run()
    assert not app.exception
    assert app.selectbox(key="position:other_desk").value == "POS-GAS-2001"
    assert not app.checkbox
    assert not any("Synthetic model explanation" in item.value for item in app.text)


def test_saved_actions_can_be_authorized_without_another_llm_call(app, monkeypatch, tmp_path):
    app.run()
    button(app, "Prepare action").click().run()
    for key in ("LLM_ENDPOINT", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    app.run()
    assert button(app, "Prepare action").disabled and button(app, "Investigate position").disabled
    consent(app).check().run()
    button(app, "Approve submission").click().run()
    assert not app.exception
    with closing(Store(tmp_path / "position.sqlite")) as store:
        assert store.submission_count() == 1


def test_modify_recalculates_storage_and_requires_fresh_explicit_authorization(app, tmp_path):
    app.run()
    button(app, "Prepare action").click().run()
    consent(app).check().run()
    target = next(item for item in app.text_input if item.label == "Delivery quantity (MMBtu)")
    target.set_value("68000").run()
    button(app, "Modify proposal").click().run()
    assert not app.exception and not consent(app).value
    assert button(app, "Approve submission").disabled
    with closing(Store(tmp_path / "position.sqlite")) as store:
        drafts = store.list_drafts(demo_principal("scheduler"))
        assert len(drafts) == 2 and drafts[0].payload.storage_to == "14000"
        assert drafts[0].status == "PROPOSED" and drafts[1].status == "SUPERSEDED"
        assert store.submission_count() == 0


def test_reject_and_invalid_manual_quantity_never_commit(app, tmp_path):
    app.run()
    button(app, "Prepare action").click().run()
    target = next(item for item in app.text_input if item.label == "Delivery quantity (MMBtu)")
    target.set_value("not a quantity").run()
    button(app, "Modify proposal").click().run()
    assert not app.exception and app.error
    app.run()
    reason = next(item for item in app.text_input if item.label == "Rejection reason")
    reason.set_value("Use another route after desk review.").run()
    button(app, "Reject").click().run()
    assert not app.exception
    with closing(Store(tmp_path / "position.sqlite")) as store:
        assert store.list_drafts(demo_principal("scheduler"))[0].status == "REJECTED"
        assert store.submission_count() == 0


@pytest.mark.parametrize("user,checked", [("scheduler", False), ("analyst", True)])
def test_server_rejects_forged_submit_without_consent_or_authorizer_role(
    app,
    tmp_path,
    monkeypatch,
    user,
    checked,
):
    app.run()
    app.selectbox(key="persona").select(user).run()
    button(app, "Prepare action").click().run()
    if checked:
        consent(app).check().run()
    original = ui.st.button
    forged = False

    def submit(label, *args, **kwargs):
        nonlocal forged
        value = original(label, *args, **kwargs)
        if label == "Approve submission" and not forged:
            forged = True
            return True
        return value

    monkeypatch.setattr(ui.st, "button", submit)
    app.run()
    assert not app.exception and app.error
    with closing(Store(tmp_path / "position.sqlite")) as store:
        assert store.submission_count() == 0


def test_failed_inference_does_not_restore_a_previous_success(app, llm_transport):
    app.run()
    button(app, "Prepare action").click().run()
    llm_transport["behavior"] = "error"
    button(app, "Investigate position").click().run()
    assert not app.exception and any("CONFIGURATION_ERROR" in item.value for item in app.error)
    app.run()
    assert not any("Synthetic model explanation" in item.value for item in app.text)


def test_latest_nomination_or_forecast_is_rechecked_before_ui_submission(
    app, tmp_path, monkeypatch
):
    app.run()
    button(app, "Prepare action").click().run()
    data = PositionBook.load().data.model_dump(mode="json")
    data["positions"][0]["forecast"].update(version="3", demand="66000")
    changed = PositionBook(type(PositionBook.load().data).model_validate(data))
    monkeypatch.setattr(PositionBook, "load", classmethod(lambda cls, path=None: changed))
    app.run()
    consent(app).check().run()
    button(app, "Approve submission").click().run()
    assert not app.exception and any("SOURCE_CHANGED" in item.value for item in app.error)
    with closing(Store(tmp_path / "position.sqlite")) as store:
        assert store.submission_count() == 0
