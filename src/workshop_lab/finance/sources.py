from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import os
import re
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol

from .models import COLUMNS, DataIssue, Dataset, Fact, FinanceError, Passage

SOURCES = ("excel", "power-bi")
FABRIC_IQ_MCP_URL = "https://fabriciq.svc.cloud.microsoft/v1/mcp/fabriciq"
FABRIC_IQ_VARIANT = "Fabric.Routing.FabricIQ.V2"
POWERBI_SCOPE = "https://analysis.windows.net/powerbi/api/.default"
SEARCH_SCOPE = "https://search.azure.com/.default"
DEFAULT_DAX = (
    "EVALUATE SELECTCOLUMNS('Finance', \"Scenario\", 'Finance'[Scenario], "
    "\"Period\", 'Finance'[Period], \"Segment\", 'Finance'[Segment], "
    "\"Account\", 'Finance'[Account], \"Amount\", 'Finance'[Amount], "
    "\"Currency\", 'Finance'[Currency])"
)
HEADER_SCAN_ROWS = 10


def samples_dir() -> Path:
    module = Path(__file__).resolve()
    packaged = module.with_name("data")
    return packaged if packaged.is_dir() else module.parents[3] / "fixtures" / "finance"


def default_workbook() -> Path:
    configured = os.getenv("FINANCE_WORKBOOK", "").strip()
    return Path(configured) if configured else samples_dir() / "northwind-fy2026.xlsx"


class FinanceSource(Protocol):
    name: str

    def load(self) -> Dataset: ...


class _Builder:
    """Collects rows into facts and records rows that cannot be used."""

    def __init__(self) -> None:
        self.facts: list[Fact] = []
        self.issues: list[DataIssue] = []
        self.unusable: set[tuple[str, str, str, str]] = set()

    def add(
        self, fact_id: str, values: dict[str, Any], amount: Any, citation: str, formula=False
    ) -> None:
        labels = {
            k: str(values.get(k) or "").strip()
            for k in ("Scenario", "Period", "Segment", "Account")
        }
        currency = str(values.get("Currency") or "").strip().upper()
        if not all(labels.values()):
            missing = [k for k, v in labels.items() if not v]
            self.issues.append(
                DataIssue(
                    kind="missing_value",
                    detail=f"Row has no {', '.join(missing)}. The row is excluded.",
                    citations=[citation],
                )
            )
            return
        key = (labels["Scenario"], labels["Period"], labels["Segment"], labels["Account"])
        name = " ".join(key)
        problem: DataIssue | None = None
        if formula and amount is None:
            problem = DataIssue(
                kind="uncached_formula",
                detail=f"{name}: formula has no calculated value. "
                "Open and save the workbook in Excel.",
                citations=[citation],
            )
        elif amount is None or (isinstance(amount, str) and not amount.strip()):
            problem = DataIssue(
                kind="missing_value", detail=f"{name}: amount is blank.", citations=[citation]
            )
        elif isinstance(amount, bool) or not isinstance(amount, int | float | Decimal | str):
            problem = DataIssue(
                kind="invalid_value",
                detail=f"{name}: amount is not a number.",
                citations=[citation],
            )
        elif isinstance(amount, str):
            parsed = parse_number(amount)
            if parsed is None:
                problem = DataIssue(
                    kind="invalid_value",
                    detail=f"{name}: amount {amount.strip()!r} is not a number.",
                    citations=[citation],
                )
            else:
                amount = parsed
        if problem is None and not currency:
            problem = DataIssue(
                kind="missing_value", detail=f"{name}: currency is blank.", citations=[citation]
            )
        if problem is not None:
            self.issues.append(problem)
            self.unusable.add(key)
            return
        self.facts.append(
            Fact(
                id=fact_id,
                scenario=key[0],
                period=key[1],
                segment=key[2],
                account=key[3],
                amount=Decimal(str(amount)),
                currency=currency,
                citation=citation,
            )
        )

    def dataset(self, **fields: Any) -> Dataset:
        groups: dict[tuple, list[Fact]] = defaultdict(list)
        for fact in self.facts:
            groups[(fact.scenario, fact.period, fact.segment, fact.account)].append(fact)
        for key, facts in groups.items():
            currencies = sorted({fact.currency for fact in facts})
            if len(currencies) > 1:
                self.issues.append(
                    DataIssue(
                        kind="mixed_currency",
                        detail=f"{' '.join(key)}: rows use {', '.join(currencies)}. "
                        "Amounts in different currencies are not added.",
                        citations=[fact.citation for fact in facts],
                    )
                )
                self.unusable.add(key)
        return Dataset(
            loaded_at=datetime.now(UTC),
            facts=self.facts,
            issues=self.issues,
            unusable=sorted(self.unusable),
            **fields,
        )


def parse_number(text: str) -> Decimal | None:
    cleaned = text.strip().replace(",", "")
    if not re.fullmatch(r"-?\d+(\.\d+)?", cleaned):
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


class ExcelSource:
    name = "excel"

    def __init__(
        self,
        path: Path | None = None,
        sheet: str | None = None,
        data: bytes | None = None,
        filename: str | None = None,
    ) -> None:
        self.path = Path(path) if path else default_workbook()
        if data is not None:
            self.path = Path(filename or "upload.xlsx")
        self.data = data
        self.sheet = sheet or os.getenv("FINANCE_SHEET", "Ledger").strip() or "Ledger"

    def load(self) -> Dataset:
        try:
            from openpyxl import load_workbook
        except ImportError as error:
            raise FinanceError(
                'Install the finance extra: pip install -c requirements.lock -e ".[finance]"'
            ) from error
        if self.data is None and not self.path.is_file():
            raise FinanceError(f"Workbook not found: {self.path}")
        data = self.data if self.data is not None else self.path.read_bytes()
        try:
            values = load_workbook(io.BytesIO(data), data_only=True)
            formulas = load_workbook(io.BytesIO(data), data_only=False)
        except Exception as error:
            raise FinanceError(f"Cannot open workbook {self.path.name}.") from error
        if self.sheet not in values.sheetnames:
            raise FinanceError(
                f"Sheet {self.sheet!r} not found. Sheets: {', '.join(values.sheetnames)}."
            )
        sheet, raw = values[self.sheet], formulas[self.sheet]
        header_row, columns = self._header(sheet)
        builder = _Builder()
        amount_column = columns["Amount"]
        for row in sheet.iter_rows(min_row=header_row + 1):
            cells = {name: row[index] for name, index in columns.items() if index < len(row)}
            if all(cell.value in (None, "") for cell in cells.values()):
                continue
            amount_cell = cells["Amount"]
            formula_value = raw.cell(row=amount_cell.row, column=amount_column + 1).value
            is_formula = isinstance(formula_value, str) and formula_value.startswith("=")
            reference = f"{self.path.name}:{self.sheet}!{amount_cell.coordinate}"
            builder.add(
                reference,
                {name: cell.value for name, cell in cells.items()},
                amount_cell.value,
                reference,
                formula=is_formula,
            )
        return builder.dataset(
            source=self.name,
            name=self.path.name,
            provider="Excel workbook",
            sha256=hashlib.sha256(data).hexdigest(),
        )

    def _header(self, sheet) -> tuple[int, dict[str, int]]:
        wanted = {column.lower(): column for column in COLUMNS}
        for row in sheet.iter_rows(min_row=1, max_row=HEADER_SCAN_ROWS):
            found = {}
            for index, cell in enumerate(row):
                label = str(cell.value or "").strip().lower()
                if label in wanted:
                    found[wanted[label]] = index
            if len(found) == len(COLUMNS):
                return row[0].row, found
        raise FinanceError(
            f"No header row with {', '.join(COLUMNS)} in the first {HEADER_SCAN_ROWS} rows."
        )


# --- MCP sources -----------------------------------------------------------------------------


class McpClient(Protocol):
    def list_tools(self) -> list[dict[str, Any]]: ...

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]: ...


class StreamableHttpMcpClient:
    """Minimal MCP client over Streamable HTTP. Each call opens a fresh session."""

    def __init__(self, url: str, headers: Callable[[], dict[str, str]]) -> None:
        self.url = url
        self.headers = headers

    async def _run(self, operation):
        try:
            from mcp import ClientSession
            from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
        except ImportError as error:
            raise FinanceError(
                'Install the finance extra: pip install -c requirements.lock -e ".[finance]"'
            ) from error
        async with create_mcp_http_client(headers=self.headers()) as http:
            async with streamable_http_client(self.url, http_client=http) as streams:
                async with ClientSession(streams[0], streams[1]) as session:
                    await session.initialize()
                    return await operation(session)

    def _sync(self, operation):
        try:
            return asyncio.run(self._run(operation))
        except FinanceError:
            raise
        except Exception as error:
            raise FinanceError(f"MCP request failed: {type(error).__name__}.") from error

    def list_tools(self) -> list[dict[str, Any]]:
        async def operation(session):
            result = await session.list_tools()
            return [tool.model_dump(mode="json", by_alias=True) for tool in result.tools]

        return self._sync(operation)

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        async def operation(session):
            result = await session.call_tool(name, arguments)
            return result.model_dump(mode="json", by_alias=True)

        return self._sync(operation)


def _token_headers(scope: str) -> Callable[[], dict[str, str]]:
    def headers() -> dict[str, str]:
        try:
            from azure.identity import DefaultAzureCredential
        except ImportError as error:
            raise FinanceError(
                'Install the finance extra: pip install -c requirements.lock -e ".[finance]"'
            ) from error
        try:
            token = DefaultAzureCredential().get_token(scope).token
        except Exception as error:
            raise FinanceError(
                f"Cannot get an Azure token for {scope}: {type(error).__name__}."
            ) from error
        return {"Authorization": f"Bearer {token}"}

    return headers


def _schema(tools: list[dict[str, Any]], name: str) -> dict[str, Any]:
    for tool in tools:
        if tool.get("name") == name:
            return tool.get("inputSchema") or tool.get("input_schema") or {}
    available = ", ".join(sorted(str(t.get("name")) for t in tools)) or "none"
    raise FinanceError(f"MCP server has no {name} tool. Tools: {available}.")


def _match(properties: dict[str, Any], pattern: str) -> str | None:
    for key in properties:
        if re.search(pattern, key, re.IGNORECASE):
            return key
    return None


def _is_error(result: dict[str, Any]) -> bool:
    return bool(result.get("isError") or result.get("is_error"))


def _texts(result: dict[str, Any]) -> list[str]:
    texts = []
    for block in result.get("content") or []:
        if block.get("type") == "text":
            texts.append(block.get("text", ""))
        elif block.get("type") == "resource":
            resource = block.get("resource") or {}
            if "text" in resource:
                texts.append(resource["text"])
    return texts


def _is_row(item: Any) -> bool:
    return (
        isinstance(item, dict)
        and bool(item)
        and not any(isinstance(value, dict | list) for value in item.values())
    )


def _find_rows(value: Any) -> list[dict[str, Any]] | None:
    if isinstance(value, list) and value and all(_is_row(item) for item in value):
        return value
    if isinstance(value, dict):
        for key in ("rows", "results", "data", "tables", "value"):
            if key in value:
                found = _find_rows(value[key])
                if found is not None:
                    return found
        for item in value.values():
            found = _find_rows(item)
            if found is not None:
                return found
    if isinstance(value, list):
        for item in value:
            found = _find_rows(item)
            if found is not None:
                return found
    return None


def rows_from_result(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Read tabular rows from structured content, JSON text or CSV text."""

    structured = result.get("structuredContent") or result.get("structured_content")
    rows = _find_rows(structured) if structured else None
    if rows is not None:
        return rows
    for text in _texts(result):
        try:
            rows = _find_rows(json.loads(text))
        except json.JSONDecodeError:
            rows = None
        if rows is not None:
            return rows
        if "," in text and "\n" in text:
            parsed = list(csv.DictReader(io.StringIO(text.strip())))
            if parsed and len(parsed[0]) > 1:
                return parsed
    raise FinanceError("Query result has no rows in a format this client reads.")


def _column(name: str) -> str:
    """Normalize DAX column names such as Finance[Amount] or [Amount]."""

    match = re.search(r"\[([^\]]+)\]\s*$", name)
    return (match.group(1) if match else name).strip()


class PowerBISource:
    """Runs a fixed DAX query through the Fabric IQ (Power BI) MCP ExecuteQuery tool."""

    name = "power-bi"

    def __init__(self, client: McpClient | None = None) -> None:
        self.url = os.getenv("FABRIC_IQ_MCP_URL", FABRIC_IQ_MCP_URL).strip() or FABRIC_IQ_MCP_URL
        self.model_id = os.getenv("POWERBI_SEMANTIC_MODEL_ID", "").strip()
        self.query = os.getenv("FINANCE_DAX_QUERY", "").strip() or DEFAULT_DAX
        self.tool = os.getenv("FINANCE_MCP_TOOL", "ExecuteQuery").strip() or "ExecuteQuery"
        self.client = client

    def _client(self) -> McpClient:
        if self.client is not None:
            return self.client
        token = _token_headers(POWERBI_SCOPE)
        return StreamableHttpMcpClient(
            self.url, lambda: {**token(), "X-Variants": FABRIC_IQ_VARIANT}
        )

    def arguments(self, schema: dict[str, Any]) -> dict[str, Any]:
        override = os.getenv("FINANCE_MCP_ARGS", "").strip()
        if override:
            try:
                extra = json.loads(override)
            except json.JSONDecodeError as error:
                raise FinanceError("FINANCE_MCP_ARGS must be a JSON object.") from error
            if not isinstance(extra, dict):
                raise FinanceError("FINANCE_MCP_ARGS must be a JSON object.")
        else:
            extra = {}
        properties = schema.get("properties") or {}
        model_key = _match(properties, r"semantic.?model|dataset|artifact|item.?id")
        query_key = _match(properties, r"dax|query")
        if not query_key or (not model_key and not extra):
            raise FinanceError(
                f"Cannot map {self.tool} inputs ({', '.join(properties) or 'none'}). "
                "Set FINANCE_MCP_ARGS."
            )
        arguments: dict[str, Any] = {query_key: self.query}
        if model_key:
            arguments[model_key] = self.model_id
        rows_key = _match(properties, r"max.?rows")
        if rows_key:
            arguments[rows_key] = 5000
        arguments.update(extra)
        return arguments

    def load(self) -> Dataset:
        if not self.model_id and not os.getenv("FINANCE_MCP_ARGS", "").strip():
            raise FinanceError("Set POWERBI_SEMANTIC_MODEL_ID to use the Power BI source.")
        client = self._client()
        arguments = self.arguments(_schema(client.list_tools(), self.tool))
        result = client.call_tool(self.tool, arguments)
        if _is_error(result):
            detail = " ".join(_texts(result))[:300]
            raise FinanceError(f"{self.tool} returned an error. {detail}".strip())
        builder = _Builder()
        label = self.model_id or "semantic-model"
        for number, row in enumerate(rows_from_result(result), start=1):
            values = {_column(str(k)): v for k, v in row.items()}
            missing = [column for column in COLUMNS if column not in values]
            if missing:
                raise FinanceError(f"Query result is missing columns: {', '.join(missing)}.")
            reference = f"power-bi:{label}:row {number}"
            builder.add(reference, values, values["Amount"], reference)
        return builder.dataset(source=self.name, name=label, provider="Power BI semantic model")


def get_source(name: str | None = None, path: Path | None = None) -> FinanceSource:
    selected = (name or os.getenv("FINANCE_SOURCE", "excel")).strip().lower() or "excel"
    if selected == "excel":
        return ExcelSource(path)
    if selected == "power-bi":
        return PowerBISource()
    raise FinanceError(f"Unknown finance source {selected!r}. Use: {', '.join(SOURCES)}.")


class FoundryIQContext:
    """Retrieves passages from a Foundry IQ knowledge base through its MCP endpoint."""

    tool = "knowledge_base_retrieve"

    def __init__(self, client: McpClient | None = None) -> None:
        self.url = os.getenv("KB_MCP_ENDPOINT", "").strip()
        self.client = client

    def _client(self) -> McpClient:
        if self.client is not None:
            return self.client
        if not self.url:
            raise FinanceError("Set KB_MCP_ENDPOINT to the knowledge base MCP endpoint.")
        key = os.getenv("AZURE_SEARCH_API_KEY", "").strip()
        headers = (lambda: {"api-key": key}) if key else _token_headers(SEARCH_SCOPE)
        return StreamableHttpMcpClient(self.url, headers)

    def retrieve(self, query: str) -> list[Passage]:
        if not query.strip():
            raise FinanceError("Enter a question.")
        client = self._client()
        properties = _schema(client.list_tools(), self.tool).get("properties") or {}
        if "queries" in properties:
            arguments: dict[str, Any] = {"queries": [query]}
        else:
            key = _match(properties, r"query|request|question|input") or "query"
            arguments = {key: query}
        result = client.call_tool(self.tool, arguments)
        if _is_error(result):
            raise FinanceError(f"{self.tool} returned an error.")
        passages = []
        for number, text in enumerate(_texts(result), start=1):
            if text.strip():
                passages.append(Passage(citation=f"knowledge-base:{number}", text=text.strip()))
        return passages
