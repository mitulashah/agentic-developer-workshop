import time
from contextlib import closing
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

from workshop_lab import ui
from workshop_lab.domain import CargoBook
from workshop_lab.models import SourceChanged, demo_principal
from workshop_lab.store import Store


@pytest.fixture
def app(tmp_path, monkeypatch, llm_transport):
    monkeypatch.setenv("WORKSHOP_LAB_STATE_DIR", str(tmp_path))
    return AppTest.from_file(str(Path(ui.__file__)), default_timeout=20)


def button(app, label):
    return next(item for item in app.button if item.label == label)


def transaction_button(app, action):
    return next(item for item in app.button if item.key and item.key.startswith(action + ":"))


def test_ui_runs_llm_then_requires_independent_approval_and_durable_record(
    app, tmp_path, llm_transport
):
    app.run()
    assert not app.exception
    button(app, "Draft exception").click().run()
    assert not app.exception
    assert (
        transaction_button(app, "approve").disabled and transaction_button(app, "record").disabled
    )
    path = tmp_path / "supply-trading.sqlite"
    with closing(Store(path)) as store:
        drafts = store.list_drafts(demo_principal("trader"))
        assert len(drafts) == 1 and store.case_count() == 0
    app.selectbox(key="persona").select("reviewer").run()
    assert not app.exception
    assert transaction_button(app, "approve").disabled
    app.checkbox[0].check().run()
    transaction_button(app, "approve").click().run()
    assert not app.exception and transaction_button(app, "record").disabled
    with closing(Store(path)) as store:
        assert store.show_draft(drafts[0].id, demo_principal("trader")).status == "APPROVED"
        assert store.case_count() == 0
    app.selectbox(key="persona").select("trader").run()
    transaction_button(app, "record").click().run()
    assert not app.exception
    with closing(Store(path)) as store:
        case = store.list_cases(demo_principal("trader"))[0]
        assert store.case_count() == 1
    transaction_button(app, "record").click().run()
    app.run()
    with closing(Store(path)) as store:
        assert store.list_cases(demo_principal("trader")) == (case,)
    assert len(llm_transport["requests"]) == 2


def test_ui_cannot_use_a_previous_personas_review_or_leak_their_results(app, tmp_path):
    app.run()
    button(app, "Draft exception").click().run()
    app.checkbox[0].check().run()
    app.selectbox(key="persona").select("reviewer").run()
    assert not app.checkbox[0].value and transaction_button(app, "approve").disabled
    app.selectbox(key="persona").select("products").run()
    assert not app.exception and not app.checkbox
    assert app.selectbox(key="cargo:products").value == "CARGO-2001"
    assert not any("Synthetic model explanation" in item.value for item in app.text)


def test_ui_without_llm_configuration_disables_agent_not_saved_review(
    app, monkeypatch, llm_transport
):
    for key in ("LLM_ENDPOINT", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    app.run()
    assert not app.exception
    assert button(app, "Review cargo").disabled and button(app, "Draft exception").disabled
    assert not llm_transport["requests"]


def test_failed_inference_does_not_restore_an_older_success(app, llm_transport):
    app.run()
    button(app, "Draft exception").click().run()
    llm_transport["behavior"] = "error"
    button(app, "Review cargo").click().run()
    assert not app.exception and any("CONFIGURATION_ERROR" in item.value for item in app.error)
    app.run()
    assert not any("Synthetic model explanation" in item.value for item in app.text)


@pytest.mark.parametrize("owner,age", [("reviewer", 0), ("trader", 901)])
def test_ui_blocks_self_approval_and_expired_approval(app, tmp_path, owner, age):
    principal = demo_principal(owner)
    with closing(
        Store(tmp_path / "supply-trading.sqlite", clock=lambda: time.time() - age)
    ) as store:
        store.create_draft(
            principal, "test", CargoBook.load().assess("CARGO-1001", principal), "POL-CRUDE-REVIEW"
        )
    app.run()
    app.selectbox(key="persona").select("reviewer").run()
    app.checkbox[0].check().run()
    assert not app.exception and transaction_button(app, "approve").disabled


def test_ui_surfaces_source_change_and_records_nothing(app, tmp_path, monkeypatch):
    principal = demo_principal("trader")
    book = CargoBook.load()
    with closing(Store(tmp_path / "supply-trading.sqlite")) as store:
        draft = store.create_draft(
            principal, "test", book.assess("CARGO-1001", principal), "POL-CRUDE-REVIEW"
        )
        store.approve(draft.id, draft.fingerprint, demo_principal("reviewer"))
    data = book.data.model_dump(mode="json")
    data["nominations"][0]["quantity"] = "104000"
    changed = CargoBook(type(book.data).model_validate(data))
    monkeypatch.setattr(CargoBook, "load", classmethod(lambda cls, path=None: changed))
    app.run()
    transaction_button(app, "record").click().run()
    assert not app.exception
    assert any(SourceChanged.code in item.value for item in app.error)
    with closing(Store(tmp_path / "supply-trading.sqlite")) as store:
        assert store.case_count() == 0


def test_ui_rejects_an_approval_click_without_review_consent(app, tmp_path, monkeypatch):
    app.run()
    button(app, "Draft exception").click().run()
    app.selectbox(key="persona").select("reviewer").run()
    original = ui.st.button
    submitted = False

    def forged_submit(label, *args, **kwargs):
        nonlocal submitted
        clicked = original(label, *args, **kwargs)
        if label == "Approve reviewed draft" and not submitted:
            submitted = True
            return True
        return clicked

    monkeypatch.setattr(ui.st, "button", forged_submit)
    app.run()
    assert not app.exception
    with closing(Store(tmp_path / "supply-trading.sqlite")) as store:
        assert store.list_drafts(demo_principal("reviewer"))[0].status == "PROPOSED"
        assert store.case_count() == 0


def test_comparison_does_not_clear_unchecked_terminal_or_convert_mismatched_units(monkeypatch):
    book = CargoBook.load()
    principal = demo_principal("trader")
    nomination = book.nomination("CARGO-1005", principal)
    contract = book.contract(nomination.contract_id, principal)
    rendered = []
    monkeypatch.setattr(ui.st, "html", rendered.append)
    ui.comparison_table(contract, nomination, book.assess(nomination.cargo_id, principal))
    terminal_row = rendered[-1].split('<th scope="row">Terminal</th>')[1].split("</tr>")[0]
    assert "Demo Terminal B" in terminal_row and "Not checked" in terminal_row
    assert "Matched" not in terminal_row

    data = book.data.model_dump(mode="json")
    data["nominations"][0]["unit"] = "tonne"
    changed = CargoBook(type(book.data).model_validate(data))
    nomination = changed.nomination("CARGO-1001", principal)
    contract = changed.contract(nomination.contract_id, principal)
    ui.comparison_table(contract, nomination, changed.assess(nomination.cargo_id, principal))
    quantity_row = rendered[-1].split('<th scope="row">Quantity</th>')[1].split("</tr>")[0]
    assert "103,000 tonne" in quantity_row and "Not checked" in quantity_row
    assert "Within tolerance" not in quantity_row


def test_comparison_renders_untrusted_source_text_as_text(monkeypatch):
    book = CargoBook.load()
    principal = demo_principal("trader")
    data = book.data.model_dump(mode="json")
    data["nominations"][0]["grade"] = '<img src=x onerror="alert(1)">'
    changed = CargoBook(type(book.data).model_validate(data))
    nomination = changed.nomination("CARGO-1001", principal)
    contract = changed.contract(nomination.contract_id, principal)
    rendered = []
    monkeypatch.setattr(ui.st, "html", rendered.append)
    ui.comparison_table(contract, nomination, changed.assess(nomination.cargo_id, principal))
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in rendered[0]
    assert "<img" not in rendered[0]
