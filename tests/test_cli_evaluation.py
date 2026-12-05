import json

from workshop_lab import evaluation
from workshop_lab.cli import main
from workshop_lab.knowledge import Knowledge


def test_cli_approval_lost_response_and_recovery(tmp_path, capsys):
    state = ["--state-dir", str(tmp_path)]
    assert main(["run", "Draft a VPN ticket", "--user", "alice", *state]) == 0
    draft = json.loads(capsys.readouterr().out)["draft"]
    assert main(["execute", draft["id"], "--user", "alice", *state]) == 2
    denied = capsys.readouterr()
    assert not denied.out
    assert json.loads(denied.err)["error"] == "APPROVAL_REQUIRED"
    assert (
        main(
            ["approve", draft["id"], "--fingerprint", draft["fingerprint"], "--user", "bob", *state]
        )
        == 0
    )
    capsys.readouterr()
    assert (
        main(["execute", draft["id"], "--user", "alice", "--fault", "lost_response", *state]) == 2
    )
    lost = capsys.readouterr()
    assert not lost.out and json.loads(lost.err)["error"] == "TOOL_TIMEOUT"
    assert main(["execute", draft["id"], "--user", "alice", *state]) == 0
    first = json.loads(capsys.readouterr().out)
    assert main(["execute", draft["id"], "--user", "alice", *state]) == 0
    assert json.loads(capsys.readouterr().out) == first


def test_blocked_run_is_explicit_and_live_preflight_does_not_fallback(
    tmp_path, capsys, monkeypatch
):
    assert (
        main(
            ["run", "Draft a VPN ticket", "--fault", "search_timeout", "--state-dir", str(tmp_path)]
        )
        == 2
    )
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "blocked" and result["error"] == "TOOL_TIMEOUT"
    assert result["draft"] is None
    monkeypatch.delenv("FOUNDRY_PROJECT_ENDPOINT", raising=False)
    monkeypatch.delenv("FOUNDRY_MODEL", raising=False)
    assert main(["preflight", "--mode", "live"]) == 2
    error = capsys.readouterr()
    assert not error.out
    assert json.loads(error.err)["error"] == "CONFIGURATION_ERROR"


def test_evaluation_records_a_real_failure_and_report_contract(tmp_path, monkeypatch):
    def broken_lookup(lab):
        lab.knowledge = Knowledge(())
        evaluation.lookup(lab)

    monkeypatch.setattr(evaluation, "CASES", (("lookup", broken_lookup),))
    output = tmp_path / "run.json"
    summary = evaluation.evaluate(output, tmp_path)
    assert summary["passed"] == 0 and summary["total"] == 1
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert set(payload) == {"cases"}
    case = payload["cases"][0]
    assert set(case) == {"id", "passed", "latency_ms"}
    assert case["id"] == "lookup" and case["passed"] is False
    assert type(case["latency_ms"]) is int and case["latency_ms"] >= 0
    metadata = json.loads(output.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert metadata["cloud_model_evaluated"] is False
    assert "lookup" in metadata["failures"]
