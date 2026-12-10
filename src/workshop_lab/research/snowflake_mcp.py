"""Fixed read-only search through a Snowflake-managed MCP server (remote HTTP).

The research agent never sees the MCP server's tools. The registry calls exactly one
configured tool (a CORTEX_SEARCH_SERVICE_QUERY tool over a curated search service) with
``{"query", "columns", "limit"}`` and maps each result row into Evidence cited like
connector mode. SQL execution
and agent tools are refused, so no arbitrary SQL reaches Snowflake.

Settings (server-side only):
* RESEARCH_SNOWFLAKE_MODE=mcp
* RESEARCH_SNOWFLAKE_MCP_URL: https://<account>.snowflakecomputing.com/api/v2/databases/
  <database>/schemas/<schema>/mcp-servers/<name>
* RESEARCH_SNOWFLAKE_MCP_TOKEN: OAuth access token or programmatic access token for a
  least-privileged role (USAGE on the MCP server and the search service only).
* RESEARCH_SNOWFLAKE_MCP_TOOL: name of the fixed search tool in the server specification.

Each result row must expose id, observed_at (timezone-aware ISO 8601), text and units
columns; anything else is rejected rather than guessed.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import re
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlsplit

from .models import ResearchError

COLUMNS = ("id", "observed_at", "text", "units")
CONNECT_TIMEOUT_SECONDS = 20.0
READ_TIMEOUT_SECONDS = 60.0
TOTAL_TIMEOUT_SECONDS = 90.0
MAX_TOOL_PAGES = 10
MAX_TEXT_CHARS = 8000
_PATH = re.compile(
    r"/api/v2/databases/([^/]+)/schemas/([^/]+)/mcp-servers/([^/]+)/?",
)
_TOOL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
# Tools whose arguments carry SQL or free-form agent instructions are not search tools.
_UNSAFE_ARGUMENTS = {"sql", "statement", "statements", "message", "messages", "text"}


def validate(url: str, token: str, tool: str) -> tuple[bool, str]:
    """Check the fixed MCP configuration without contacting Snowflake."""

    missing = [
        f"RESEARCH_SNOWFLAKE_MCP_{name}"
        for name, value in (("URL", url), ("TOKEN", token), ("TOOL", tool))
        if not value
    ]
    if missing:
        return False, f"RESEARCH_SNOWFLAKE_MODE=mcp requires {', '.join(missing)}."
    try:
        parts = urlsplit(url)
        parts.port
    except ValueError:
        return False, "RESEARCH_SNOWFLAKE_MCP_URL must be a valid URL."
    host = parts.hostname or ""
    local = host in {"localhost", "127.0.0.1", "::1"}
    if (
        not (parts.scheme == "https" or (parts.scheme == "http" and local))
        or not host
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
        or not _PATH.fullmatch(parts.path)
    ):
        return False, (
            "RESEARCH_SNOWFLAKE_MCP_URL must be https://<account>.snowflakecomputing.com"
            "/api/v2/databases/<database>/schemas/<schema>/mcp-servers/<name> with no "
            "credentials, query or fragment."
        )
    if not local and not host.endswith(".snowflakecomputing.com"):
        return False, "RESEARCH_SNOWFLAKE_MCP_URL must be a snowflakecomputing.com account URL."
    if "_" in host:
        return False, (
            "Use hyphens, not underscores, in the RESEARCH_SNOWFLAKE_MCP_URL account host."
        )
    if any(ch in token for ch in "\r\n") or token != token.strip():
        return False, "RESEARCH_SNOWFLAKE_MCP_TOKEN must be a single-line token."
    if not _TOOL.fullmatch(tool):
        return False, "RESEARCH_SNOWFLAKE_MCP_TOOL must be an MCP tool name."
    if importlib.util.find_spec("mcp") is None:
        return (
            False,
            "Snowflake MCP requires the optional extra: "
            'pip install -c requirements.lock -e ".[research]".',
        )
    return True, (
        f"Snowflake-managed MCP server, fixed read-only search tool {tool}; "
        "live connectivity not yet verified."
    )


@asynccontextmanager
async def _session(url: str, token: str):
    from mcp import ClientSession
    from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
    from mcp.shared._httpx_utils import httpx2

    timeout = httpx2.Timeout(CONNECT_TIMEOUT_SECONDS, read=READ_TIMEOUT_SECONDS)
    headers = {"Authorization": f"Bearer {token}"}
    async with create_mcp_http_client(headers=headers, timeout=timeout) as http:
        async with streamable_http_client(url, http_client=http) as streams:
            async with ClientSession(streams[0], streams[1]) as session:
                yield session


def _dump(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json", by_alias=True)
    if not isinstance(value, dict):
        raise ResearchError("Snowflake MCP returned a malformed response.")
    return value


async def _find_tool(session, tool: str) -> dict[str, Any]:
    params = None
    for _ in range(MAX_TOOL_PAGES):
        listed = _dump(await session.list_tools(params=params))
        for item in listed.get("tools") or []:
            if isinstance(item, dict) and item.get("name") == tool:
                return item
        cursor = listed.get("nextCursor") or listed.get("next_cursor")
        if not cursor:
            break
        from mcp.types import PaginatedRequestParams

        params = PaginatedRequestParams(cursor=cursor)
    raise ResearchError(
        f"Snowflake MCP server does not expose tool {tool} to this role; check the server "
        "specification and USAGE grants."
    )


def _check_search_tool(tool: dict[str, Any]) -> None:
    schema = tool.get("inputSchema") or tool.get("input_schema") or {}
    properties = schema.get("properties") if isinstance(schema, dict) else None
    names = {str(name).lower() for name in properties} if isinstance(properties, dict) else set()
    if names & _UNSAFE_ARGUMENTS or (names and "query" not in names):
        raise ResearchError(
            "RESEARCH_SNOWFLAKE_MCP_TOOL must be a read-only search tool that takes a query; "
            "SQL execution, Analyst and agent tools are not allowed."
        )


async def _search(session, tool: str, query: str, limit: int) -> dict[str, Any]:
    await session.initialize()
    _check_search_tool(await _find_tool(session, tool))
    result = await session.call_tool(
        tool,
        # Cortex Search returns only the search column unless columns are requested.
        {"query": query, "columns": list(COLUMNS), "limit": limit},
        read_timeout_seconds=READ_TIMEOUT_SECONDS,
    )
    return _dump(result)


async def _run(url: str, token: str, tool: str, query: str, limit: int) -> dict[str, Any]:
    async with _session(url, token) as session:
        return await _search(session, tool, query, limit)


def _leaf(error: BaseException) -> BaseException:
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    return error


def _status(error: BaseException) -> int | None:
    seen = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        response = getattr(current, "response", None)
        code = getattr(response, "status_code", None)
        if isinstance(code, int):
            return code
        current = current.__cause__ or current.__context__
    return None


def call(url: str, token: str, tool: str, query: str, limit: int) -> dict[str, Any]:
    """Run one fixed search call; errors never include the URL, token or server text."""

    try:
        return asyncio.run(
            asyncio.wait_for(_run(url, token, tool, query, limit), TOTAL_TIMEOUT_SECONDS)
        )
    except BaseException as raw:
        error = _leaf(raw)
        if isinstance(error, ResearchError):
            raise error from None
        if isinstance(error, (TimeoutError, asyncio.TimeoutError)):
            raise ResearchError(
                f"Snowflake MCP search timed out after {TOTAL_TIMEOUT_SECONDS:.0f} seconds; "
                "no simulated fallback."
            ) from None
        if isinstance(raw, (KeyboardInterrupt, SystemExit)):
            raise
        status = _status(error)
        if status in (401, 403):
            raise ResearchError(
                f"Snowflake MCP rejected the token (HTTP {status}); check "
                "RESEARCH_SNOWFLAKE_MCP_TOKEN, its role and USAGE grants."
            ) from None
        detail = f"HTTP {status}" if status else type(error).__name__
        raise ResearchError(
            f"Snowflake MCP search failed ({detail}); no simulated fallback."
        ) from None


def _parse_results(result: dict[str, Any]) -> list[Any]:
    if result.get("isError") or result.get("is_error"):
        raise ResearchError(
            "Snowflake MCP search tool returned an error; check the tool, search service "
            "and grants. No simulated fallback."
        )
    candidates: list[Any] = [
        result.get("structuredContent"),
        result.get("structured_content"),
        result,
    ]
    for item in result.get("content") or []:
        if isinstance(item, dict) and item.get("type") == "text":
            try:
                candidates.append(json.loads(item.get("text") or ""))
            except ValueError:
                continue
    for candidate in candidates:
        if isinstance(candidate, dict) and isinstance(candidate.get("results"), list):
            return candidate["results"]
    raise ResearchError("Snowflake MCP returned a malformed search response (no results list).")


def rows(result: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    """Validated evidence rows from a tool result; one invalid row rejects the response."""

    parsed = []
    for raw in _parse_results(result)[:limit]:
        if not isinstance(raw, dict):
            raise ResearchError("Snowflake MCP returned a malformed search result row.")
        lowered = {str(key).lower(): value for key, value in raw.items()}
        values = {column: lowered.get(column) for column in COLUMNS}
        if not all(isinstance(value, str) and value.strip() for value in values.values()):
            raise ResearchError(
                "Snowflake MCP search results must include id, observed_at, text and units; "
                "request those columns from the search service."
            )
        if not _ID.fullmatch(values["id"]):
            raise ResearchError("Snowflake MCP returned an invalid result ID.")
        values["text"] = values["text"][:MAX_TEXT_CHARS]
        parsed.append(values)
    return parsed
