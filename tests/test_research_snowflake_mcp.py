import os
from contextlib import asynccontextmanager

import pytest

from workshop_lab.research import snowflake_mcp
from workshop_lab.research.models import ResearchError
from workshop_lab.research.sources import SourceRegistry

URL = (
    "https://acme-research.snowflakecomputing.com/api/v2/databases/RESEARCH_DB"
    "/schemas/PUBLIC/mcp-servers/RESEARCH_MCP"
)
TOKEN = "secret-pat-value-123"
SEARCH_SCHEMA = {
    "type": "object",
    "properties": {"query": {}, "columns": {}, "filter": {}, "limit": {}},
}
ROW = {
    "id": "sf-gas-9",
    "observed_at": "2026-11-30T15:00:00+00:00",
    "text": "Synthetic Henry Hub gas exposure rose.",
    "units": "MMBtu",
}


@pytest.fixture(autouse=True)
def mcp_env(monkeypatch):
    for key in os.environ:
        if key.startswith("RESEARCH_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("RESEARCH_SNOWFLAKE_MODE", "mcp")
    monkeypatch.setenv("RESEARCH_SNOWFLAKE_MCP_URL", URL)
    monkeypatch.setenv("RESEARCH_SNOWFLAKE_MCP_TOKEN", TOKEN)
    monkeypatch.setenv("RESEARCH_SNOWFLAKE_MCP_TOOL", "research-search")


class FakeSession:
    def __init__(self, result=None, schema=SEARCH_SCHEMA, error=None):
        self.result = result if result is not None else {"results": [ROW]}
        self.schema = schema
        self.error = error
        self.calls = []

    async def initialize(self):
        if self.error:
            raise self.error

    async def list_tools(self, params=None):
        return {"tools": [{"name": "research-search", "inputSchema": self.schema}]}

    async def call_tool(self, name, arguments, read_timeout_seconds=None):
        self.calls.append((name, arguments, read_timeout_seconds))
        return self.result


def use(monkeypatch, session):
    opened = []

    @asynccontextmanager
    async def fake(url, token):
        opened.append((url, token))
        yield session

    monkeypatch.setattr(snowflake_mcp, "_session", fake)
    return opened


def test_mcp_search_maps_fixed_tool_results_to_evidence(tmp_path, monkeypatch):
    session = FakeSession(result={"content": [], "structuredContent": {"results": [ROW]}})
    opened = use(monkeypatch, session)
    registry = SourceRegistry(tmp_path)
    status = {item.source: item for item in registry.statuses()}["snowflake"]
    assert status.available and status.mode == "mcp"
    assert TOKEN not in status.detail

    [evidence] = registry.search("snowflake", "gas exposure", 3)

    assert opened == [(URL, TOKEN)]
    assert session.calls == [
        (
            "research-search",
            {
                "query": "gas exposure",
                "columns": ["id", "observed_at", "text", "units"],
                "limit": 3,
            },
            snowflake_mcp.READ_TIMEOUT_SECONDS,
        )
    ]
    assert evidence.id == "snowflake:live:sf-gas-9"
    assert evidence.mode == "live"
    assert evidence.provider == "Snowflake managed MCP (Cortex Search)"
    assert evidence.citation == "snowflake://RESEARCH_ANALYTICS#sf-gas-9"
    assert evidence.units == "MMBtu"
    assert evidence.observed_at.utcoffset() is not None


def test_mcp_text_content_results_are_parsed(tmp_path, monkeypatch):
    import json

    use(
        monkeypatch,
        FakeSession(result={"content": [{"type": "text", "text": json.dumps({"results": [ROW]})}]}),
    )
    assert SourceRegistry(tmp_path).search("snowflake", "gas")[0].text == ROW["text"]


@pytest.mark.parametrize(
    ("result", "message"),
    [
        ({"content": [{"type": "text", "text": "not json"}]}, "malformed"),
        ({"results": [{**ROW, "units": None}]}, "id, observed_at, text and units"),
        ({"results": [{**ROW, "observed_at": "2026-11-30T15:00:00"}]}, "timezone"),
        ({"results": [{**ROW, "id": "bad id]"}]}, "invalid result ID"),
        ({"isError": True, "content": [{"type": "text", "text": TOKEN}]}, "returned an error"),
    ],
)
def test_mcp_malformed_or_error_results_fail_without_fallback(
    tmp_path, monkeypatch, result, message
):
    use(monkeypatch, FakeSession(result=result))
    registry = SourceRegistry(tmp_path)
    with pytest.raises(ResearchError, match=message) as raised:
        registry.search("snowflake", "gas")
    assert TOKEN not in str(raised.value)
    status = {item.source: item for item in registry.statuses()}["snowflake"]
    assert not status.available and status.mode == "mcp"


def test_mcp_refuses_sql_or_agent_tools(tmp_path, monkeypatch):
    session = FakeSession(schema={"type": "object", "properties": {"sql": {}}})
    use(monkeypatch, session)
    with pytest.raises(ResearchError, match="read-only search tool"):
        SourceRegistry(tmp_path).search("snowflake", "gas")
    assert session.calls == []


def test_mcp_transport_errors_are_sanitized(tmp_path, monkeypatch):
    class Response:
        status_code = 401

    error = RuntimeError(f"401 for {URL} with Bearer {TOKEN}")
    error.response = Response()
    use(monkeypatch, FakeSession(error=ExceptionGroup("tasks", [error])))
    with pytest.raises(ResearchError, match="rejected the token") as raised:
        SourceRegistry(tmp_path).search("snowflake", "gas")
    assert TOKEN not in str(raised.value) and URL not in str(raised.value)

    use(monkeypatch, FakeSession(error=ConnectionError(f"{URL} {TOKEN}")))
    with pytest.raises(ResearchError, match=r"failed \(ConnectionError\)") as raised:
        SourceRegistry(tmp_path / "b").search("snowflake", "gas")
    assert TOKEN not in str(raised.value) and URL not in str(raised.value)


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("RESEARCH_SNOWFLAKE_MCP_TOKEN", "", "MCP_TOKEN"),
        ("RESEARCH_SNOWFLAKE_MCP_TOOL", "", "MCP_TOOL"),
        ("RESEARCH_SNOWFLAKE_MCP_URL", "http://acme.snowflakecomputing.com/api/v2/x", "https"),
        (
            "RESEARCH_SNOWFLAKE_MCP_URL",
            "https://example.com/api/v2/databases/d/schemas/s/mcp-servers/m",
            "snowflakecomputing",
        ),
        ("RESEARCH_SNOWFLAKE_MCP_URL", URL.replace("acme-research", "acme_research"), "hyphens"),
        ("RESEARCH_SNOWFLAKE_MCP_TOOL", "bad tool;", "tool name"),
    ],
)
def test_mcp_settings_are_validated_before_any_call(tmp_path, monkeypatch, name, value, message):
    opened = use(monkeypatch, FakeSession())
    monkeypatch.setenv(name, value)
    registry = SourceRegistry(tmp_path)
    status = {item.source: item for item in registry.statuses()}["snowflake"]
    assert not status.available and message in status.detail
    with pytest.raises(ResearchError, match=message):
        registry.search("snowflake", "gas")
    assert opened == []


def test_other_modes_unchanged(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_SNOWFLAKE_MODE", "simulated")
    assert SourceRegistry(tmp_path).search("snowflake", "gas")[0].mode == "simulated"
