from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from workshop_lab.finance import agent as finance_agent
from workshop_lab.finance.calc import resolve_cells, summarize, trend, variance
from workshop_lab.finance.cli import main as finance_main
from workshop_lab.finance.evaluation import evaluate
from workshop_lab.finance.models import FinanceError
from workshop_lab.finance.samples import write_sample_workbooks
from workshop_lab.finance.sources import (
    ExcelSource,
    FoundryIQContext,
    PowerBISource,
    parse_number,
    rows_from_result,
    samples_dir,
)

try:
    from openpyxl import Workbook
except ImportError as error:
    raise unittest.SkipTest("Finance extra not installed.") from error

SAMPLE = samples_dir() / "northwind-fy2026.xlsx"
ISSUES = samples_dir() / "northwind-data-issues.xlsx"
EXECUTE_SCHEMA = {
    "properties": {"semanticModelId": {"type": "string"}, "daxQuery": {"type": "string"}}
}
ROWS = [
    {"Finance[Scenario]": "Actual", "Finance[Period]": "2026-Q2", "Finance[Segment]": "Gas",
     "Finance[Account]": "Revenue", "Finance[Amount]": 1000, "Finance[Currency]": "USD"},
    {"Finance[Scenario]": "Actual", "Finance[Period]": "2026-Q2", "Finance[Segment]": "Gas",
     "Finance[Account]": "COGS", "Finance[Amount]": 600, "Finance[Currency]": "USD"},
    {"Finance[Scenario]": "Actual", "Finance[Period]": "2026-Q2", "Finance[Segment]": "Gas",
     "Finance[Account]": "Opex", "Finance[Amount]": 100.5, "Finance[Currency]": "USD"},
]  # fmt: skip


class FakeMcp:
    def __init__(self, tools: list[dict], result: dict) -> None:
        self.tools = tools
        self.result = result
        self.calls: list[tuple[str, dict]] = []

    def list_tools(self) -> list[dict]:
        return self.tools

    def call_tool(self, name: str, arguments: dict) -> dict:
        self.calls.append((name, arguments))
        return self.result


def clean_env(**values: str):
    keys = [k for k in os.environ if k.startswith(("FINANCE_", "POWERBI_", "KB_", "FABRIC_"))]
    keys.append("AZURE_SEARCH_API_KEY")
    patch = mock.patch.dict(os.environ, values)
    patch.start()
    for key in keys:
        if key not in values:
            os.environ.pop(key, None)
    return patch


class FinanceTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.env = clean_env()
        self.addCleanup(self.env.stop)


class CalculationTests(FinanceTestCase):
    def test_summary_figures_trace_to_cells(self) -> None:
        analysis = summarize(ExcelSource(SAMPLE).load(), "2026-Q2")
        figures = analysis.figure_map()
        revenue = figures["summary:2026-Q2:actual:gas-trading:revenue"]
        self.assertEqual(revenue.value, Decimal("4250000"))
        self.assertEqual(
            resolve_cells(analysis, revenue.id),
            ["northwind-fy2026.xlsx:Ledger!E16", "northwind-fy2026.xlsx:Ledger!E17"],
        )
        self.assertEqual(figures["summary:2026-Q2:actual:gas-trading:gross_margin_pct"].display,
                         "28.0%")  # fmt: skip
        total = figures["summary:2026-Q2:actual:all-segments:operating_income"]
        self.assertEqual(total.display, "USD 1,235,000")
        self.assertEqual(len(resolve_cells(analysis, total.id)), 10)

    def test_variance_and_trend(self) -> None:
        dataset = ExcelSource(SAMPLE).load()
        figures = variance(dataset, "2026-Q2").figure_map()
        self.assertEqual(figures["variance:2026-Q2:delta:gas-trading:revenue"].display,
                         "USD 50,000")  # fmt: skip
        self.assertEqual(figures["variance:2026-Q2:delta_pct:gas-trading:operating_income"].display,
                         "21.8%")  # fmt: skip
        changes = trend(dataset, "Gas Trading", "revenue").figure_map()
        self.assertEqual(changes["trend:2026-Q3:gas-trading:revenue_change_pct"].display, "5.9%")

    def test_data_issues_block_affected_figures(self) -> None:
        dataset = ExcelSource(ISSUES).load()
        kinds = sorted({issue.kind for issue in dataset.issues})
        self.assertEqual(kinds, ["invalid_value", "missing_value", "mixed_currency",
                                 "uncached_formula"])  # fmt: skip
        figures = summarize(dataset, "2026-Q1").figure_map()
        self.assertIn("summary:2026-Q1:actual:gas-trading:gross_margin_pct", figures)
        self.assertNotIn("summary:2026-Q1:actual:all-segments:revenue", figures)

    def test_unknown_period_and_segment(self) -> None:
        dataset = ExcelSource(SAMPLE).load()
        with self.assertRaises(FinanceError):
            summarize(dataset, "2030-Q1")
        with self.assertRaises(FinanceError):
            trend(dataset, "Coal", "revenue")

    def test_parse_number(self) -> None:
        self.assertEqual(parse_number("1,250.50"), Decimal("1250.50"))
        self.assertIsNone(parse_number("n/a"))
        self.assertIsNone(parse_number("1e5"))


class ExcelSourceTests(FinanceTestCase):
    def test_header_found_below_title_and_bytes_upload(self) -> None:
        book = Workbook()
        sheet = book.active
        sheet.title = "Ledger"
        sheet.append(["Report"])
        sheet.append([])
        sheet.append(["Scenario", "Period", "Segment", "Account", "Amount", "Currency"])
        sheet.append(["Actual", "2026-Q1", "Gas", "Revenue", 10, "USD"])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ledger.xlsx"
            book.save(path)
            dataset = ExcelSource(data=path.read_bytes(), filename="upload.xlsx").load()
        self.assertEqual(dataset.facts[0].citation, "upload.xlsx:Ledger!E4")

    def test_missing_columns_and_sheet(self) -> None:
        book = Workbook()
        book.active.title = "Ledger"
        book.active.append(["Scenario", "Amount"])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.xlsx"
            book.save(path)
            with self.assertRaisesRegex(FinanceError, "header row"):
                ExcelSource(path).load()
            with self.assertRaises(FinanceError):
                ExcelSource(path, sheet="Other").load()

    def test_sample_writer_matches_fixtures(self) -> None:
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        for path in write_sample_workbooks(folder):
            ours = ExcelSource(path).load()
            fixture = ExcelSource(samples_dir() / path.name).load()
            self.assertEqual([f.model_dump() for f in ours.facts],
                             [f.model_dump() for f in fixture.facts])  # fmt: skip


class McpSourceTests(FinanceTestCase):
    def test_power_bi_maps_arguments_and_reads_structured_rows(self) -> None:
        self.env.stop()
        self.env = clean_env(POWERBI_SEMANTIC_MODEL_ID="model-1")
        client = FakeMcp(
            [{"name": "ExecuteQuery", "inputSchema": EXECUTE_SCHEMA}],
            {"structuredContent": {"results": [{"tables": [{"rows": ROWS}]}]}},
        )
        dataset = PowerBISource(client).load()
        name, arguments = client.calls[0]
        self.assertEqual(name, "ExecuteQuery")
        self.assertEqual(arguments["semanticModelId"], "model-1")
        self.assertIn("EVALUATE", arguments["daxQuery"])
        self.assertEqual(dataset.facts[2].amount, Decimal("100.5"))
        self.assertEqual(dataset.facts[0].citation, "power-bi:model-1:row 1")
        figures = summarize(dataset, "2026-Q2").figure_map()
        self.assertEqual(figures["summary:2026-Q2:actual:gas:operating_income"].display,
                         "USD 299.50")  # fmt: skip

    def test_rows_from_json_and_csv_text(self) -> None:
        text = {"content": [{"type": "text", "text": json.dumps({"rows": ROWS})}]}
        self.assertEqual(len(rows_from_result(text)), 3)
        csv_text = "Scenario,Amount\nActual,5\n"
        rows = rows_from_result({"content": [{"type": "text", "text": csv_text}]})
        self.assertEqual(rows, [{"Scenario": "Actual", "Amount": "5"}])
        with self.assertRaises(FinanceError):
            rows_from_result({"content": [{"type": "text", "text": "no table"}]})

    def test_power_bi_errors(self) -> None:
        with self.assertRaisesRegex(FinanceError, "POWERBI_SEMANTIC_MODEL_ID"):
            PowerBISource(FakeMcp([], {})).load()
        self.env.stop()
        self.env = clean_env(POWERBI_SEMANTIC_MODEL_ID="m")
        failing = FakeMcp(
            [{"name": "ExecuteQuery", "inputSchema": EXECUTE_SCHEMA}],
            {"isError": True, "content": [{"type": "text", "text": "Access denied"}]},
        )
        with self.assertRaisesRegex(FinanceError, "Access denied"):
            PowerBISource(failing).load()
        unmapped = FakeMcp([{"name": "ExecuteQuery", "inputSchema": {"properties": {"x": {}}}}], {})
        with self.assertRaisesRegex(FinanceError, "FINANCE_MCP_ARGS"):
            PowerBISource(unmapped).load()
        with self.assertRaisesRegex(FinanceError, "no ExecuteQuery"):
            PowerBISource(FakeMcp([{"name": "Other"}], {})).load()

    def test_foundry_iq_context(self) -> None:
        client = FakeMcp(
            [{"name": "knowledge_base_retrieve",
              "inputSchema": {"properties": {"queries": {"type": "array"}}}}],
            {"content": [{"type": "text", "text": "Budget policy text"},
                         {"type": "text", "text": " "}]},
        )  # fmt: skip
        passages = FoundryIQContext(client).retrieve("budget policy")
        self.assertEqual(client.calls[0][1], {"queries": ["budget policy"]})
        self.assertEqual([p.citation for p in passages], ["knowledge-base:1"])
        with self.assertRaisesRegex(FinanceError, "KB_MCP_ENDPOINT"):
            FoundryIQContext().retrieve("x")


class NarrativeTests(FinanceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.analysis = summarize(ExcelSource(SAMPLE).load(), "2026-Q2")
        self.revenue = "summary:2026-Q2:actual:gas-trading:revenue"

    def payload(self, statement: str, ids: list[str], summary: str = "") -> dict:
        return {"summary": summary, "findings": [{"statement": statement, "figure_ids": ids}]}

    def test_rejects_unsupported_numbers_and_unknown_ids(self) -> None:
        ok = finance_agent.validate(
            self.analysis, self.payload("Gas revenue was USD 4,250,000 in 2026-Q2.",
                                        [self.revenue]), "test")  # fmt: skip
        self.assertEqual(ok.findings[0].figure_ids, [self.revenue])
        with self.assertRaisesRegex(FinanceError, "does not match"):
            finance_agent.validate(
                self.analysis, self.payload("Revenue was USD 4,300,000.", [self.revenue]), "t"
            )
        with self.assertRaisesRegex(FinanceError, "unknown figure"):
            finance_agent.validate(self.analysis, self.payload("x", ["made-up"]), "t")
        with self.assertRaisesRegex(FinanceError, "cites no figures"):
            finance_agent.validate(self.analysis, self.payload("x", []), "t")
        with self.assertRaisesRegex(FinanceError, "summary"):
            finance_agent.validate(
                self.analysis, self.payload("ok", [self.revenue], "Grew 99%."), "t"
            )

    def test_agent_review_uses_agent_reference(self) -> None:
        reply = self.payload("Gas Trading revenue USD 4,250,000.", [self.revenue])
        responses = mock.Mock()
        responses.create.return_value = SimpleNamespace(output_text=json.dumps(reply))
        client = SimpleNamespace(responses=responses)
        reviewed = finance_agent.review_with_agent(self.analysis, client)
        self.assertEqual(reviewed.narrative.reviewer, "foundry-agent")
        body = responses.create.call_args.kwargs["extra_body"]
        self.assertEqual(body["agent_reference"]["name"], "finance-analyst")
        sent = json.loads(responses.create.call_args.kwargs["input"])
        self.assertNotIn("facts", sent)
        responses.create.return_value = SimpleNamespace(output_text="not json")
        with self.assertRaisesRegex(FinanceError, "not JSON"):
            finance_agent.review_with_agent(self.analysis, client)

    def test_create_agent_with_and_without_knowledge_base(self) -> None:
        project = mock.Mock()
        project.agents.create_version.return_value = SimpleNamespace(name="finance-analyst",
                                                                     version=3)  # fmt: skip
        self.env.stop()
        self.env = clean_env(FINANCE_AGENT_MODEL="gpt-4.1")
        result = finance_agent.create_agent(project)
        self.assertEqual(result, {"name": "finance-analyst", "version": "3",
                                  "knowledge_base": False})  # fmt: skip
        definition = project.agents.create_version.call_args.kwargs["definition"]
        self.assertEqual(definition.model, "gpt-4.1")
        self.env.stop()
        self.env = clean_env(
            FINANCE_AGENT_MODEL="gpt-4.1",
            FINANCE_KB_CONNECTION="knowledge-base-mcp",
            KB_MCP_ENDPOINT="https://search.example/knowledgebases/kb/mcp",
        )
        self.assertTrue(finance_agent.create_agent(project)["knowledge_base"])
        tool = project.agents.create_version.call_args.kwargs["definition"].tools[0]
        self.assertEqual(tool.project_connection_id, "knowledge-base-mcp")
        self.env.stop()
        self.env = clean_env()
        with self.assertRaisesRegex(FinanceError, "FINANCE_AGENT_MODEL"):
            finance_agent.create_agent(project)


class EvaluationAndCliTests(FinanceTestCase):
    def test_local_evaluations_pass(self) -> None:
        result = evaluate()
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["cases"], 4)

    def test_cli_analyze_and_errors(self) -> None:
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        out = folder / "analysis.json"
        with mock.patch("sys.stdout"):
            code = finance_main(["analyze", "variance", "--workbook", str(SAMPLE),
                                 "--out", str(out)])  # fmt: skip
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.read_text())["narrative"]["reviewer"], "rules")
        with mock.patch("sys.stderr"):
            self.assertEqual(finance_main(["analyze", "summary", "--period", "1999-Q1",
                                           "--workbook", str(SAMPLE)]), 2)  # fmt: skip


class UiTests(FinanceTestCase):
    def test_analyze_shows_findings_and_clears_stale_results(self) -> None:
        from streamlit.testing.v1 import AppTest

        self.enterContext(mock.patch.dict(os.environ, {"FOUNDRY_PROJECT_ENDPOINT": ""}))
        app = AppTest.from_file(str(Path(finance_agent.__file__).with_name("ui.py")),
                                default_timeout=60).run()  # fmt: skip
        self.assertFalse(app.exception)
        calculate = next(b for b in app.button if b.label == "Calculate")
        calculate.click().run()
        self.assertFalse(app.exception)
        self.assertIn("Findings", [h.value for h in app.subheader])
        self.assertEqual([t.label for t in app.tabs], ["Analyze", "Knowledge base"])
        self.assertEqual(list(app.dataframe[0].value.columns), ["Figure", "Value"])
        self.assertTrue({"Calculation details", "Export", "Processing options"}
                        <= {e.label for e in app.expander})  # fmt: skip
        app.selectbox(key="finance_workbook").select("Sample with data issues").run()
        self.assertNotIn("finance_analysis_result", app.session_state)
        self.assertNotIn("Findings", [h.value for h in app.subheader])
        app.selectbox(key="finance_period").select("2026-Q1").run()
        next(b for b in app.button if b.label == "Calculate").click().run()
        self.assertTrue(any("data issues" in w.value for w in app.warning))

    def test_analyze_calls_agent_when_foundry_is_configured(self) -> None:
        from streamlit.testing.v1 import AppTest

        endpoint = {"FOUNDRY_PROJECT_ENDPOINT": "https://example.invalid/api/projects/p"}
        self.enterContext(mock.patch.dict(os.environ, endpoint))

        def fake_review(analysis):
            reviewed = finance_agent.review_with_rules(analysis)
            narrative = reviewed.narrative.model_copy(update={"reviewer": "foundry-agent"})
            return reviewed.model_copy(update={"narrative": narrative})

        self.enterContext(mock.patch.object(finance_agent, "review_with_agent", fake_review))
        app = AppTest.from_file(str(Path(finance_agent.__file__).with_name("ui.py")),
                                default_timeout=60).run()  # fmt: skip
        self.assertEqual(app.selectbox(key="finance_reviewer").value, "foundry")
        next(b for b in app.button if b.label == "Calculate").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("Narrative: Foundry agent" in c.value for c in app.caption))


if __name__ == "__main__":
    unittest.main()
