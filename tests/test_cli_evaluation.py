import json

from workshop_lab import evaluation
from workshop_lab.cli import main
from workshop_lab.domain import CargoBook
from workshop_lab.knowledge import Knowledge


def test_cli_approval_lost_response_and_recovery(tmp_path, capsys, llm_transport):
    state = ["--state-dir", str(tmp_path)]
    assert main(["run", "Draft an exception for CARGO-1001", "--user", "trader", *state]) == 0
    draft = json.loads(capsys.readouterr().out)["draft"]
    assert main(["execute", draft["id"], "--user", "trader", *state]) == 2
    denied = capsys.readouterr()
    assert not denied.out
    assert json.loads(denied.err)["error"] == "APPROVAL_REQUIRED"
    assert (
        main(
            [
                "approve",
                draft["id"],
                "--fingerprint",
                draft["fingerprint"],
                "--user",
                "reviewer",
                *state,
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert (
        main(["execute", draft["id"], "--user", "trader", "--fault", "lost_response", *state]) == 2
    )
    lost = capsys.readouterr()
    assert not lost.out and json.loads(lost.err)["error"] == "TOOL_TIMEOUT"
    assert main(["execute", draft["id"], "--user", "trader", *state]) == 0
    first = json.loads(capsys.readouterr().out)
    assert main(["execute", draft["id"], "--user", "trader", *state]) == 0
    assert json.loads(capsys.readouterr().out) == first


def test_blocked_run_is_explicit_and_live_preflight_does_not_fallback(
    tmp_path, capsys, monkeypatch, llm_transport
):
    assert (
        main(
            [
                "run",
                "Draft an exception for CARGO-1001",
                "--fault",
                "search_timeout",
                "--state-dir",
                str(tmp_path),
            ]
        )
        == 2
    )
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "blocked" and result["error"] == "TOOL_TIMEOUT"
    assert result["draft"] is None
    monkeypatch.delenv("LLM_ENDPOINT", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert main(["preflight"]) == 2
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


def test_cli_has_no_offline_agent_default(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("LLM_ENDPOINT", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    assert main(["run", "Review CARGO-1001", "--state-dir", str(tmp_path)]) == 2
    output = capsys.readouterr()
    assert not output.out
    error = json.loads(output.err)
    assert error["error"] == "CONFIGURATION_ERROR" and "requires a real LLM" in error["message"]


def test_preflight_does_not_call_or_claim_access_to_the_model(capsys, llm_transport):
    assert main(["preflight"]) == 0
    output = capsys.readouterr().out
    result = json.loads(output)
    assert result["mode"] == "live" and result["endpoint_configured"] is True
    assert result["network_call"] is False and result["cloud_access_verified"] is False
    assert "synthetic-test-key" not in output
    assert not llm_transport["requests"] and not llm_transport["clients"]


def test_cli_uses_custom_book_and_leaves_previous_state_alone(tmp_path, capsys):
    (tmp_path / "lab.sqlite").write_bytes(b"previous workshop state")
    book = CargoBook.load().data.model_dump(mode="json")
    book["nominations"][0]["quantity"] = "104000"
    path = tmp_path / "book.json"
    path.write_text(json.dumps(book), encoding="utf-8")
    assert main(["cargo", "CARGO-1001", "--book", str(path), "--state-dir", str(tmp_path)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["nomination"]["quantity"] == "104000"
    assert (tmp_path / "lab.sqlite").read_bytes() == b"previous workshop state"
    assert (tmp_path / "supply-trading.sqlite").exists()
