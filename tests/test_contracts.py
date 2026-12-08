import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from workshop_lab.cli import main as root_main
from workshop_lab.contracts import agent, ui
from workshop_lab.contracts.cli import main as contracts_main
from workshop_lab.contracts.compare import compare_clauses, compare_documents, key_values, term_for
from workshop_lab.contracts.evaluation import evaluate, samples_dir
from workshop_lab.contracts.extraction import (
    ContentUnderstandingExtractor,
    DocumentIntelligenceExtractor,
    LocalExtractor,
    extract_file,
    get_extractor,
)
from workshop_lab.contracts.models import Clause, ContractError
from workshop_lab.contracts.samples import markdown_to_pdf

SAMPLES = samples_dir()


def load(name, side="A"):
    return extract_file(SAMPLES / name, side, LocalExtractor())


def statuses(report):
    return {finding.term: finding.status for finding in report.findings}


@pytest.fixture
def seller_buyer():
    return compare_documents(load("gas-supply-seller.md"), load("gas-supply-buyer.md", "B"))


def test_local_extraction_keeps_numbers_pages_and_skips_preamble():
    document = load("gas-supply-seller.md")
    assert [c.number for c in document.clauses] == [str(n) for n in range(1, 13)]
    assert document.clauses[0].heading == "Parties"
    assert document.clauses[0].citation(document.name) == "gas-supply-seller.md §1 p.1"
    assert document.page_count == 3
    assert document.extracted_at.tzinfo is not None
    assert len(document.sha256) == 64


@pytest.mark.parametrize(
    ("data", "name", "message"),
    [
        (b"", "empty.md", "empty"),
        (b"plain text with no sections", "notes.md", "No numbered sections"),
        (b"## 1. Term\nOne year.", "contract.docx", "Local extraction supports"),
        (b"\xff\xfe\xfa", "bad.md", "not UTF-8"),
    ],
)
def test_local_extraction_rejects_unusable_input(data, name, message):
    with pytest.raises(ContractError, match=message):
        LocalExtractor().extract(data, name, "A")


def test_sample_pair_statuses_values_and_citations(seller_buyer):
    assert statuses(seller_buyer) == {
        "parties": "equivalent",
        "term": "equivalent",
        "quantity": "equivalent",
        "delivery_point": "equivalent",
        "price": "equivalent",
        "payment": "different",
        "termination": "different",
        "force_majeure": "missing",
        "limitation_of_liability": "equivalent",
        "confidentiality": "needs_review",
        "assignment": "needs_review",
        "governing_law": "different",
        "credit_support": "missing",
    }
    findings = {f.term: f for f in seller_buyer.findings}
    assert findings["payment"].a_values == ["20 days"]
    assert findings["payment"].b_values == ["25 days"]
    assert findings["force_majeure"].b == []
    assert findings["force_majeure"].a[0].citation == "gas-supply-seller.md §8 p.2"
    assert findings["credit_support"].a == []
    assert seller_buyer.counts() == {
        "equivalent": 6,
        "different": 3,
        "missing": 2,
        "needs_review": 2,
    }


def test_reordered_copy_is_fully_equivalent():
    report = compare_documents(
        load("gas-supply-seller.md"), load("gas-supply-seller-renumbered.md", "B")
    )
    assert set(statuses(report).values()) == {"equivalent"}
    assert len(report.findings) == 12


def test_polarity_change_needs_review_and_number_words_normalize():
    a = [Clause(id="A1", side="A", heading="Assignment", text="Neither party may assign this.")]
    b = [Clause(id="B1", side="B", heading="Assignment", text="Either party may assign this.")]
    assert compare_clauses(a, b)[0] == "needs_review"
    assert key_values("within thirty (30) days and $5,000,000") == ["$5000000", "30 days"]
    assert term_for("Termination for Convenience") == "termination"
    assert term_for("Contract Term") == "term"
    assert term_for("Insurance") == "other:insurance"


def test_pdf_round_trip_matches_markdown_comparison():
    pdf = markdown_to_pdf((SAMPLES / "gas-supply-buyer.md").read_text(encoding="utf-8"))
    assert pdf.startswith(b"%PDF-")
    pdf_doc = LocalExtractor().extract(pdf, "buyer.pdf", "B")
    report = compare_documents(load("gas-supply-seller.md"), pdf_doc)
    assert report.counts()["different"] == 3
    assert {f.b[0].citation for f in report.findings if f.term == "payment"} == {"buyer.pdf §6 p.2"}


def test_unconfigured_azure_extractors_fail_without_fallback(monkeypatch):
    for name in ("DOCUMENTINTELLIGENCE_ENDPOINT", "CONTENTUNDERSTANDING_ENDPOINT"):
        monkeypatch.delenv(name, raising=False)
    for extractor in ("document-intelligence", "content-understanding"):
        with pytest.raises(ContractError, match="ENDPOINT"):
            get_extractor(extractor).extract(b"%PDF-1.4", "a.pdf", "A")
    with pytest.raises(ContractError, match="Unknown extractor"):
        get_extractor("ocr")


def _poller(result):
    return SimpleNamespace(result=lambda: result)


def test_document_intelligence_maps_paragraph_roles_and_pages():
    paragraphs = [
        SimpleNamespace(role="title", content="Agreement", bounding_regions=[]),
        SimpleNamespace(
            role="sectionHeading",
            content="1. Payment Terms",
            bounding_regions=[SimpleNamespace(page_number=2)],
        ),
        SimpleNamespace(
            role=None,
            content="Pay within 20 days.",
            bounding_regions=[SimpleNamespace(page_number=2)],
        ),
        SimpleNamespace(
            role="pageFooter", content="Page 2", bounding_regions=[SimpleNamespace(page_number=2)]
        ),
    ]
    result = SimpleNamespace(paragraphs=paragraphs, pages=[1, 2], content="")
    client = SimpleNamespace(begin_analyze_document=lambda *a, **k: _poller(result))
    document = DocumentIntelligenceExtractor(client=client).extract(b"pdf", "a.pdf", "A")
    assert document.provider == "document-intelligence"
    assert [(c.number, c.heading, c.text, c.page) for c in document.clauses] == [
        ("1", "Payment Terms", "Pay within 20 days.", 2)
    ]


def test_content_understanding_maps_spans_to_pages():
    text = "1. Payment Terms\nPay within 20 days."
    paragraphs = [
        SimpleNamespace(
            role="sectionHeading",
            content="1. Payment Terms",
            span=SimpleNamespace(offset=0, length=16),
        ),
        SimpleNamespace(
            role=None, content="Pay within 20 days.", span=SimpleNamespace(offset=17, length=19)
        ),
    ]
    pages = [
        SimpleNamespace(page_number=1, spans=[SimpleNamespace(offset=0, length=16)]),
        SimpleNamespace(page_number=2, spans=[SimpleNamespace(offset=16, length=len(text))]),
    ]
    content = SimpleNamespace(paragraphs=paragraphs, pages=pages, markdown=text)
    client = SimpleNamespace(
        begin_analyze_binary=lambda *a, **k: _poller(SimpleNamespace(contents=[content]))
    )
    document = ContentUnderstandingExtractor(client=client).extract(b"pdf", "a.pdf", "A")
    assert document.provider == "content-understanding"
    assert [(c.heading, c.text, c.page) for c in document.clauses] == [
        ("Payment Terms", "Pay within 20 days.", 1)
    ]


def _agent_payload(items, summary="Document B changes payment terms.", **overrides):
    findings = []
    for item in items:
        entry = {
            "term": item["term"],
            "status": "equivalent",
            "a_clause_ids": [c["id"] for c in item["document_a"]],
            "b_clause_ids": [c["id"] for c in item["document_b"]],
            "summary": "Same effect.",
        }
        entry.update(overrides.get(item["term"], {}))
        findings.append(entry)
    return {"findings": findings, "summary": summary}


class FakeResponses:
    """Test double for the Foundry OpenAI client; no service is called."""

    def __init__(self, build):
        self.build = build
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(output_text=json.dumps(self.build(json.loads(kwargs["input"]))))


def test_agent_review_only_refines_unsettled_terms(seller_buyer, monkeypatch):
    monkeypatch.setenv("CONTRACTS_AGENT_NAME", "contract-comparison")
    fake = FakeResponses(
        lambda body: _agent_payload(
            body["terms"], assignment={"status": "different", "summary": "Assignment allowed."}
        )
    )
    reviewed = agent.review_with_agent(seller_buyer, openai_client=SimpleNamespace(responses=fake))
    sent = {item["term"] for item in json.loads(fake.calls[0]["input"])["terms"]}
    assert sent == {"confidentiality", "assignment"}
    assert fake.calls[0]["extra_body"]["agent_reference"]["name"] == "contract-comparison"
    result = statuses(reviewed)
    assert result["assignment"] == "different"
    assert result["confidentiality"] == "equivalent"
    assert result["payment"] == "different"
    assert result["force_majeure"] == "missing"
    assert reviewed.reviewer == "foundry-agent"
    assert reviewed.summary == "Document B changes payment terms."
    sent = json.loads(fake.calls[0]["input"])
    assert {d["term"] for d in sent["differences"]} == {
        f.term for f in seller_buyer.findings if f.status in ("different", "missing")
    }
    assert len(sent["differences"]) == 5
    assert sent["counts"] == seller_buyer.counts()


def test_agent_summarizes_even_when_no_terms_need_review(monkeypatch):
    monkeypatch.setenv("CONTRACTS_AGENT_NAME", "contract-comparison")
    report = compare_documents(
        load("gas-supply-seller.md"), load("gas-supply-seller-renumbered.md", "B")
    )
    assert not agent.review_items(report)
    fake = FakeResponses(lambda body: _agent_payload(body["terms"], summary="No differences."))
    reviewed = agent.review_with_agent(report, openai_client=SimpleNamespace(responses=fake))
    assert len(fake.calls) == 1
    assert reviewed.summary == "No differences."
    assert statuses(reviewed) == statuses(report)


@pytest.mark.parametrize(
    "override",
    [
        {"assignment": {"a_clause_ids": ["A99"]}},
        {"assignment": {"b_clause_ids": []}},
        {"assignment": {"status": "missing"}},
        {"assignment": {"summary": " "}},
        {"summary": " "},
        {"summary": "Payment moves to 987654 days."},
    ],
)
def test_agent_review_rejects_invalid_output(seller_buyer, override):
    request = agent.agent_input(seller_buyer)
    payload = _agent_payload(request["terms"], **override)
    with pytest.raises(ContractError, match="failed validation"):
        agent.apply_review(seller_buyer, request, payload, "x")


def test_agent_summary_may_quote_numbers_from_the_input(seller_buyer):
    request = agent.agent_input(seller_buyer)
    numbers = agent.NUMBER.findall(json.dumps(request["differences"]))
    summary = f"Document B changes {numbers[0]} and {numbers[-1]}."
    payload = _agent_payload(request["terms"], summary=summary)
    assert agent.apply_review(seller_buyer, request, payload, "x").summary == summary


def test_agent_review_rejects_unexpected_and_missing_terms(seller_buyer):
    request = agent.agent_input(seller_buyer)
    payload = _agent_payload(request["terms"])
    payload["findings"].append({**payload["findings"][0], "term": "payment"})
    with pytest.raises(ContractError, match="unexpected term"):
        agent.apply_review(seller_buyer, request, payload, "x")
    payload = _agent_payload(request["terms"])
    payload["findings"].pop()
    with pytest.raises(ContractError, match="no finding"):
        agent.apply_review(seller_buyer, request, payload, "x")


def test_agent_unconfigured_fails_without_fallback(seller_buyer, monkeypatch):
    monkeypatch.delenv("FOUNDRY_PROJECT_ENDPOINT", raising=False)
    with pytest.raises(ContractError, match="FOUNDRY_PROJECT_ENDPOINT"):
        agent.review_with_agent(seller_buyer)


def test_local_evaluation_passes(tmp_path):
    result = evaluate(out=tmp_path / "evaluation.json")
    assert result["passed"]
    assert result["cases"] == result["cases_passed"] == 4
    assert json.loads((tmp_path / "evaluation.json").read_text())["passed"]


def test_cli_compare_and_evaluate(tmp_path, capsys):
    out = tmp_path / "report.json"
    code = root_main(
        [
            "contracts",
            "compare",
            str(SAMPLES / "gas-supply-seller.md"),
            str(SAMPLES / "gas-supply-buyer.md"),
            "--out",
            str(out),
        ]
    )
    assert code == 0
    assert json.loads(out.read_text())["reviewer"] == "rules"
    capsys.readouterr()
    assert contracts_main(["evaluate", "--out", str(tmp_path / "e.json")]) == 0
    assert contracts_main(["compare", "missing.md", "other.md"]) == 2
    assert "File not found" in capsys.readouterr().err
    assert contracts_main(["sample-pdfs", "--out", str(tmp_path / "pdfs")]) == 0
    assert (tmp_path / "pdfs" / "gas-supply-seller.pdf").read_bytes().startswith(b"%PDF-")


def test_ui_sends_samples_to_azure_extractors_as_pdf():
    assert ui.sample_document("gas-supply-seller.md", "local")[1] == "gas-supply-seller.md"
    for extractor in ("document-intelligence", "content-understanding"):
        data, name = ui.sample_document("gas-supply-seller.md", extractor)
        assert name == "gas-supply-seller.pdf"
        assert data.startswith(b"%PDF-")


def test_ui_compares_sample_pair_and_shows_citations(monkeypatch):
    monkeypatch.delenv("FOUNDRY_PROJECT_ENDPOINT", raising=False)
    app = AppTest.from_file(str(Path(ui.__file__)), default_timeout=20).run()
    assert not app.exception
    assert app.title[0].value == "Contract comparison"
    next(b for b in app.button if b.label == "Compare").click().run()
    assert not app.exception
    assert [m.value for m in app.metric] == ["6", "3", "2", "2"]
    labels = [e.label for e in app.expander]
    assert any("Payment terms" in label for label in labels)
    assert not any("Parties" in label for label in labels)
    captions = " ".join(c.value for c in app.caption)
    assert "gas-supply-seller.md §6 p.2" in captions


def test_ui_clears_results_when_inputs_change_and_reports_all_equivalent(monkeypatch):
    monkeypatch.delenv("FOUNDRY_PROJECT_ENDPOINT", raising=False)
    app = AppTest.from_file(str(Path(ui.__file__)), default_timeout=20).run()
    assert not app.tabs
    labels = [e.label for e in app.expander]
    assert "Processing options" in labels
    next(b for b in app.button if b.label == "Compare").click().run()
    assert app.metric and "contracts_report" in app.session_state
    app.selectbox(key="contracts_pair").set_value("Seller form vs reordered copy").run()
    assert not app.metric and "contracts_report" not in app.session_state
    next(b for b in app.button if b.label == "Compare").click().run()
    assert not app.exception
    assert [s.value for s in app.success] == ["All terms equivalent"]
    assert {"Document details", "Export"} <= {e.label for e in app.expander}
    assert "Extraction: Local · Review: Rules" in app.caption[0].value


def test_ui_reports_unconfigured_agent(monkeypatch):
    monkeypatch.delenv("FOUNDRY_PROJECT_ENDPOINT", raising=False)
    app = AppTest.from_file(str(Path(ui.__file__)), default_timeout=20).run()
    app.selectbox(key="contracts_reviewer").set_value("foundry").run()
    next(b for b in app.button if b.label == "Compare").click().run()
    assert "FOUNDRY_PROJECT_ENDPOINT" in app.error[0].value
    assert not app.metric


def test_ui_calls_agent_when_foundry_is_configured(monkeypatch):
    monkeypatch.setenv("FOUNDRY_PROJECT_ENDPOINT", "https://example.invalid/api/projects/p")

    def fake_review(report):
        return report.model_copy(
            update={"reviewer": "foundry-agent", "summary": "Document B changes payment terms."}
        )

    monkeypatch.setattr(agent, "review_with_agent", fake_review)
    app = AppTest.from_file(str(Path(ui.__file__)), default_timeout=20).run()
    assert app.selectbox(key="contracts_reviewer").value == "foundry"
    next(b for b in app.button if b.label == "Compare").click().run()
    assert not app.exception
    assert "Review: Foundry agent" in app.caption[0].value
    assert "Document B changes payment terms." in [m.value for m in app.markdown]
