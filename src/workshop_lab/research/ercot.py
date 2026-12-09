"""Live ERCOT research providers.

* ERCOT Public API (https://developer.ercot.com): fixed read-only report
  templates for settlement point prices (NP6-905-CD) and system-wide demand
  (NP6-235-CD). Requires RESEARCH_ERCOT_USERNAME/PASSWORD (ERCOT API Explorer
  account) and RESEARCH_ERCOT_SUBSCRIPTION_KEY.
* Mock ERCOT Public API: local synthetic responses with the real report paths,
  query parameters and fields/data payload shape. Used for RESEARCH_ERCOT_MODE=mock
  and as the visibly labeled fallback when live API credentials are absent or the
  API is unavailable. Mock evidence is always marked mode "mock".
* ercot.com narrative search: a Foundry prompt agent with Grounding with Bing
  Custom Search, whose custom search instance allows only ercot.com. Results are
  URL-cited narrative evidence with no numeric record fields; they are never
  market data. Requires RESEARCH_ERCOT_WEB_AGENT and FOUNDRY_PROJECT_ENDPOINT.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, build_opener
from zoneinfo import ZoneInfo

from .models import ResearchError

API_BASE = "https://api.ercot.com/api/public-reports"
TOKEN_URL = (
    "https://ercotb2c.b2clogin.com/ercotb2c.onmicrosoft.com/"
    "B2C_1_PUBAPI-ROPC-FLOW/oauth2/v2.0/token"
)
CLIENT_ID = "fec253ea-0d06-4272-a5e6-b478baeecd70"
PRICE_REPORT = "np6-905-cd/spp_node_zone_hub"
DEMAND_REPORT = "np6-235-cd/system_wide_demand"
DEFAULT_SETTLEMENT_POINT = "HB_HOUSTON"
DEFAULT_WEB_AGENT_NAME = "ercot-web-search"
CENTRAL = ZoneInfo("America/Chicago")
MAX_TOKEN_BYTES = 256 * 1024
WEB_INSTRUCTIONS = (
    "Search ercot.com with the Bing Custom Search tool and list the most relevant ERCOT "
    "reports, market notices or press releases for the request. Cite every page you use. "
    "Do not report prices, loads or other market figures; the caller gets those from the "
    "ERCOT Public API."
)


class MockApi:
    """In-process stand-in for api.ercot.com public-reports endpoints."""

    headers = {"Ocp-Apim-Subscription-Key": "mock", "Authorization": "Bearer mock"}

    def __init__(self, document: dict):
        self.today = date.fromisoformat(document["today"])
        self.reports = document["reports"]

    @classmethod
    def load(cls) -> "MockApi":
        module = Path(__file__).resolve()
        path = module.with_name("data") / "ercot-mock-api.json"
        if not path.is_file():
            path = module.parents[3] / "fixtures" / "research" / "ercot-mock-api.json"
        try:
            return cls(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError):
            raise ResearchError("Mock ERCOT Public API data is unavailable.") from None

    def fetch(self, url: str, headers: dict[str, str]) -> dict:
        parts = urlsplit(url)
        prefix = urlsplit(API_BASE)
        if (parts.scheme, parts.netloc) != (prefix.scheme, prefix.netloc) or not set(
            self.headers
        ) <= set(headers):
            raise ResearchError("Mock ERCOT API rejected the request.")
        report = self.reports.get(parts.path.removeprefix(prefix.path + "/"))
        if report is None:
            raise ResearchError("Mock ERCOT API has no such report.")
        query = {key: values[-1] for key, values in parse_qs(parts.query).items()}
        names = [field["name"] for field in report["fields"]]
        data = []
        for row in report["data"]:
            named = dict(zip(names, row))
            if query.get("settlementPoint") not in (None, named.get("settlementPoint")):
                continue
            if "deliveryDateFrom" in query and named["deliveryDate"] < query["deliveryDateFrom"]:
                continue
            data.append(row)
        data = data[: int(query.get("size", 50))]
        meta = {**report["_meta"], "totalRecords": len(data), "totalPages": 1}
        return {**report, "_meta": meta, "data": data}


def token(username: str, password: str, opener=None) -> str:
    """Return an ERCOT Public API ID token (valid for one hour)."""

    from .sources import _NoRedirect

    body = urlencode(
        {
            "username": username,
            "password": password,
            "grant_type": "password",
            "scope": f"openid {CLIENT_ID} offline_access",
            "client_id": CLIENT_ID,
            "response_type": "id_token",
        }
    ).encode()
    request = Request(
        TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with (opener or build_opener(_NoRedirect())).open(request, timeout=20) as response:
        data = response.read(MAX_TOKEN_BYTES + 1)
    if len(data) > MAX_TOKEN_BYTES:
        raise ResearchError("ERCOT sign-in response exceeds the size limit.")
    try:
        value = json.loads(data).get("id_token", "")
    except (ValueError, AttributeError):
        value = ""
    if not isinstance(value, str) or not value or "\n" in value or "\r" in value:
        raise ResearchError("ERCOT sign-in did not return an ID token; check the username.")
    return value


def describe_failure(error: Exception, stage: str) -> str:
    """Explain an ERCOT Public API failure without exposing credentials or URLs."""

    from urllib.error import HTTPError, URLError

    if stage == "sign-in":
        hint = "check RESEARCH_ERCOT_USERNAME and RESEARCH_ERCOT_PASSWORD"
    else:
        hint = "check RESEARCH_ERCOT_SUBSCRIPTION_KEY and the API Explorer subscription"
    if isinstance(error, HTTPError):
        if error.code == 429:
            hint = "rate limited; wait a minute and retry"
        elif error.code >= 500:
            hint = "ERCOT service error; retry later"
        elif stage != "sign-in" and error.code not in (401, 403):
            hint = "the report request was rejected"
        return f"ERCOT {stage} failed (HTTP {error.code}): {hint}"
    if isinstance(error, ResearchError):
        return f"ERCOT {stage} failed: {error}"
    if isinstance(error, (URLError, TimeoutError, OSError)):
        return f"ERCOT {stage} failed ({type(error).__name__}): check network access to ercot.com"
    return f"ERCOT {stage} failed ({type(error).__name__})"


def rows(report: dict) -> list[dict[str, Any]]:
    """Convert an ERCOT report payload (fields plus data) into named rows."""

    names = [
        str(field.get("name")) for field in report.get("fields", []) if isinstance(field, dict)
    ]
    data = report.get("data")
    if not isinstance(data, list):
        raise ResearchError("ERCOT report did not contain a data list.")
    result = []
    for row in data:
        if isinstance(row, list):
            if len(row) != len(names):
                raise ResearchError("ERCOT report row does not match its fields.")
            result.append(dict(zip(names, row)))
        elif isinstance(row, dict):
            result.append(row)
        else:
            raise ResearchError("ERCOT report returned an invalid row.")
    return result


def _central(day: str, minutes: int, repeated_hour: Any) -> datetime:
    start = datetime.combine(date.fromisoformat(day), datetime.min.time())
    local = start + timedelta(minutes=minutes)
    return local.replace(tzinfo=CENTRAL, fold=1 if str(repeated_hour).lower() == "true" else 0)


def price_evidence(row: dict[str, Any], point: str) -> dict[str, Any]:
    hour, interval = int(row["deliveryHour"]), int(row["deliveryInterval"])
    if not (1 <= hour <= 24 and 1 <= interval <= 4):
        raise ResearchError("ERCOT price row has an invalid hour or interval.")
    price = float(row["settlementPointPrice"])
    ending = _central(str(row["deliveryDate"]), (hour - 1) * 60 + interval * 15, row.get("DSTFlag"))
    return {
        "id": f"spp:{point}:{row['deliveryDate']}:{hour}:{interval}",
        "observed_at": ending.isoformat(),
        "text": (
            f"ERCOT real-time settlement point price at {point}: {price} USD/MWh for the "
            f"15-minute interval ending {ending.isoformat()}."
        ),
        "units": "USD/MWh",
        "record": {
            "report": "NP6-905-CD",
            "settlement_point": point,
            "settlement_point_price": str(price),
            "delivery_date": str(row["deliveryDate"]),
            "delivery_hour": str(hour),
            "delivery_interval": str(interval),
        },
    }


def demand_evidence(row: dict[str, Any]) -> dict[str, Any]:
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", str(row["timeEnding"]))
    if not match or int(match[1]) > 24 or int(match[2]) > 59:
        raise ResearchError("ERCOT demand row has an invalid time.")
    demand = float(row["demand"])
    ending = _central(
        str(row["deliveryDate"]), int(match[1]) * 60 + int(match[2]), row.get("DSTFlag")
    )
    return {
        "id": f"demand:{row['deliveryDate']}:{row['timeEnding']}",
        "observed_at": ending.isoformat(),
        "text": (
            f"ERCOT system-wide demand: {demand} MW for the 15-minute interval ending "
            f"{ending.isoformat()}."
        ),
        "units": "MW",
        "record": {
            "report": "NP6-235-CD",
            "demand": str(demand),
            "delivery_date": str(row["deliveryDate"]),
            "time_ending": str(row["timeEnding"]),
        },
    }


def market_snapshot(
    fetch: Callable[[str, dict[str, str]], dict],
    headers: dict[str, str],
    point: str,
    today: date | None = None,
) -> list[tuple[dict[str, Any], str]]:
    """Return the latest price and demand rows with their fixed report URLs."""

    today = today or datetime.now(CENTRAL).date()
    since = (today - timedelta(days=1)).isoformat()
    price_url = f"{API_BASE}/{PRICE_REPORT}?" + urlencode(
        {"settlementPoint": point, "deliveryDateFrom": since, "size": 250}
    )
    demand_url = f"{API_BASE}/{DEMAND_REPORT}?" + urlencode(
        {"deliveryDateFrom": since, "size": 250}
    )
    prices = [price_evidence(row, point) for row in rows(fetch(price_url, headers))]
    demands = [demand_evidence(row) for row in rows(fetch(demand_url, headers))]
    result = []
    for items, url in ((prices, price_url), (demands, demand_url)):
        if not items:
            raise ResearchError("ERCOT report returned no rows for the last two days.")
        latest = max(items, key=lambda item: datetime.fromisoformat(item["observed_at"]))
        result.append((latest, url))
    return result


def _ercot_url(url: Any) -> str | None:
    try:
        parts = urlsplit(str(url))
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not (host == "ercot.com" or host.endswith(".ercot.com")):
        return None
    return parts._replace(fragment="").geturl()


def citations(response: Any) -> list[tuple[str, str]]:
    """Return unique ercot.com URL citations (url, title) from a Responses result."""

    found: dict[str, str] = {}
    for item in getattr(response, "output", None) or []:
        for part in getattr(item, "content", None) or []:
            for annotation in getattr(part, "annotations", None) or []:
                if getattr(annotation, "type", "") != "url_citation":
                    continue
                url = _ercot_url(getattr(annotation, "url", ""))
                if url and url not in found:
                    title = " ".join(str(getattr(annotation, "title", "") or "").split())
                    found[url] = title[:200] or url
    return list(found.items())


def notice_evidence(url: str, title: str, retrieved: datetime) -> dict[str, Any]:
    return {
        "id": "web:" + hashlib.sha256(url.encode()).hexdigest()[:16],
        "observed_at": retrieved.astimezone(timezone.utc).isoformat(),
        "text": f"ercot.com page: {title}. Narrative search result; not market data.",
        "units": "not applicable",
        "record": {
            "kind": "narrative web result",
            "url": url,
            "title": title,
            "observed_at_basis": "retrieval time; publication date unknown",
        },
    }


def web_agent_name(value: str) -> str:
    return value.strip() or DEFAULT_WEB_AGENT_NAME


def _project_client(endpoint: str):
    try:
        from azure.ai.projects import AIProjectClient
        from azure.identity import DefaultAzureCredential
    except ImportError:
        raise ResearchError('Install the ercot-web extra: pip install -e ".[ercot-web]"') from None
    return AIProjectClient(endpoint=endpoint, credential=DefaultAzureCredential())


def search_notices(
    query: str, agent: str, endpoint: str, limit: int, openai_client=None
) -> list[dict[str, Any]]:
    """Ask the ercot.com search agent and return cited narrative evidence."""

    project = None
    client = openai_client
    if client is None:
        project = _project_client(endpoint)
        client = project.get_openai_client()
    try:
        response = client.responses.create(
            input=f"Find ercot.com reports or notices about: {query}",
            extra_body={"agent_reference": {"type": "agent_reference", "name": agent}},
        )
    finally:
        if project is not None:
            client.close()
            project.close()
    retrieved = datetime.now(timezone.utc)
    return [notice_evidence(url, title, retrieved) for url, title in citations(response)][:limit]


def create_web_agent(
    endpoint: str, name: str, model: str, connection: str, instance: str, project=None
) -> dict[str, str]:
    """Create or version the ercot.com search prompt agent in a Foundry project."""

    missing = [
        variable
        for variable, value in (
            ("FOUNDRY_PROJECT_ENDPOINT", endpoint),
            ("RESEARCH_ERCOT_WEB_MODEL", model),
            ("RESEARCH_ERCOT_WEB_CONNECTION", connection),
            ("RESEARCH_ERCOT_WEB_INSTANCE", instance),
        )
        if not value and not (project is not None and variable == "FOUNDRY_PROJECT_ENDPOINT")
    ]
    if missing:
        raise ResearchError("Set " + ", ".join(missing) + " to create the ercot.com agent.")
    client = project or _project_client(endpoint)
    from azure.ai.projects.models import (
        BingCustomSearchConfiguration,
        BingCustomSearchPreviewTool,
        BingCustomSearchToolParameters,
        PromptAgentDefinition,
    )

    try:
        connection_id = client.connections.get(connection).id
        tool = BingCustomSearchPreviewTool(
            bing_custom_search_preview=BingCustomSearchToolParameters(
                search_configurations=[
                    BingCustomSearchConfiguration(
                        project_connection_id=connection_id, instance_name=instance
                    )
                ]
            )
        )
        agent = client.agents.create_version(
            agent_name=name,
            definition=PromptAgentDefinition(
                model=model, instructions=WEB_INSTRUCTIONS, tools=[tool]
            ),
            description="Searches ercot.com for reports and market notices.",
        )
    except Exception as error:
        raise ResearchError(f"ercot.com agent creation failed: {type(error).__name__}.") from None
    return {"name": agent.name, "version": str(agent.version)}
