import json
from contextlib import closing

from workshop_lab.cli import main
from workshop_lab.domain import PositionBook
from workshop_lab.models import demo_principal
from workshop_lab.store import Store


def test_cli_uses_real_endpoint_then_authorizes_and_submits_prepared_payload(
    tmp_path,
    capsys,
    llm_transport,
):
    state = ["--state-dir", str(tmp_path)]
    assert main(["run", "Prepare an action for POS-GAS-1001", *state]) == 0
    draft = json.loads(capsys.readouterr().out)["draft"]
    assert draft["payload"]["storage_to"] == "15000"
    assert main(["approve", draft["id"], "--fingerprint", draft["fingerprint"], *state]) == 0
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["authorized_by"] == "trader" and receipt["gateway"] == "mock-scheduling-gateway"
    assert main(["execute", draft["id"], "--user", "trader", *state]) == 0
    assert json.loads(capsys.readouterr().out)["id"] == receipt["id"]
    assert len(llm_transport["requests"]) == 2
    with closing(Store(tmp_path / "position.sqlite")) as store:
        assert store.submission_count() == 1


def test_cli_monitor_reloads_synthetic_inputs_and_does_not_repeat_unchanged_llm_work(
    tmp_path,
    capsys,
    llm_transport,
):
    data = PositionBook.load().data.model_dump(mode="json")
    data["positions"] = data["positions"][:1]
    path = tmp_path / "feeds.json"
    path.write_text(json.dumps(data))
    assert (
        main(
            [
                "monitor",
                "--book",
                str(path),
                "--state-dir",
                str(tmp_path),
                "--cycles",
                "2",
                "--interval",
                "0",
            ]
        )
        == 0
    )
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(rows[0]["changes"]) == 1 and rows[1]["changes"] == []
    assert all(row["submission_count"] == 0 for row in rows)
    assert len(llm_transport["requests"]) == 2


def test_custom_source_file_is_revalidated_on_approval_and_bad_modify_is_explicit(tmp_path, capsys):
    data = PositionBook.load().data.model_dump(mode="json")
    path = tmp_path / "feeds.json"
    path.write_text(json.dumps(data))
    with closing(Store(tmp_path / "position.sqlite")) as store:
        draft = store.create_draft(
            demo_principal("scheduler"),
            "test",
            PositionBook.load(path).assess("POS-GAS-1001", demo_principal("scheduler")),
        )
    data["positions"][0]["policy"]["permits_nomination_change"] = False
    path.write_text(json.dumps(data))
    assert (
        main(
            [
                "approve",
                draft.id,
                "--fingerprint",
                draft.fingerprint,
                "--book",
                str(path),
                "--state-dir",
                str(tmp_path),
            ]
        )
        == 2
    )
    assert json.loads(capsys.readouterr().err)["error"] == "SOURCE_CHANGED"
    assert (
        main(
            [
                "modify",
                draft.id,
                "--fingerprint",
                draft.fingerprint,
                "--delivery-quantity",
                "bad",
                "--state-dir",
                str(tmp_path),
            ]
        )
        == 2
    )
    assert json.loads(capsys.readouterr().err)["error"] == "INPUT_OR_ENVIRONMENT_ERROR"
    with closing(Store(tmp_path / "position.sqlite")) as store:
        assert store.submission_count() == 0


def test_no_offline_agent_fallback_but_position_diagnostic_does_not_need_an_llm(
    tmp_path,
    monkeypatch,
    capsys,
):
    monkeypatch.chdir(tmp_path)
    for key in ("LLM_ENDPOINT", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    assert main(["run", "Prepare an action for POS-GAS-1001", "--state-dir", str(tmp_path)]) == 2
    assert json.loads(capsys.readouterr().err)["error"] == "CONFIGURATION_ERROR"
    assert main(["position", "POS-GAS-1001", "--state-dir", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["assessment"]["physical_imbalance"] == "15000"


def test_control_evaluation_keeps_report_compatible_shape_and_labels_model_double(tmp_path, capsys):
    out = tmp_path / "evaluation.json"
    assert main(["evaluate", "--out", str(out), "--state-dir", str(tmp_path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["passed"] == result["total"]
    assert result["evaluation_kind"] == "control-test-double" and not result["live_model_verified"]
    report = json.loads(out.read_text())
    assert set(report) == {"cases"}
    assert all(set(item) == {"id", "passed", "latency_ms"} for item in report["cases"])
