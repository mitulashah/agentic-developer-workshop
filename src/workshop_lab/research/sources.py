"""Independent research providers with explicit simulated/live boundaries.

Live configuration (all credentials remain server-side):
* WEATHER: RESEARCH_WEATHER_LATITUDE/LONGITUDE; fixed Open-Meteo forecast API.
* FINANCIALS: RESEARCH_FINANCIALS_USER_AGENT and optional RESEARCH_FINANCIALS_CIK
  (defaults to 1163165)
  (organization and contact email); fixed SEC companyfacts API.
* SNOWFLAKE: RESEARCH_SNOWFLAKE_ACCOUNT/USER/WAREHOUSE/DATABASE/SCHEMA/ROLE
  plus key-pair PRIVATE_KEY_FILE (optional PRIVATE_KEY_FILE_PWD) or PASSWORD;
  optional snowflake.connector. Only RESEARCH_ANALYTICS is queried.
  RESEARCH_SNOWFLAKE_MODE=mcp instead calls one fixed Cortex Search tool on a
  Snowflake-managed MCP server (MCP_URL/MCP_TOKEN/MCP_TOOL); see snowflake_mcp.py.
* RIGHTANGLE: RESEARCH_RIGHTANGLE_ENDPOINT/TOKEN; customer-approved fixed
  read-only HTTPS GET adapter returning {"records": [evidence-like records]}.
  Approval and enterprise connectivity are the operator's responsibility.
* ERCOT: RESEARCH_ERCOT_USERNAME/PASSWORD/SUBSCRIPTION_KEY for the ERCOT
  Public API (optional SETTLEMENT_POINT), and/or RESEARCH_ERCOT_WEB_AGENT plus
  FOUNDRY_PROJECT_ENDPOINT for cited ercot.com narrative search. ERCOT also
  supports mode "mock": a local mock of the Public API. Live ERCOT falls back to
  the mock when API credentials are absent or the API fails; that evidence is
  always labeled mode "mock". See ercot.py.

Each RESEARCH_<SOURCE>_MODE defaults to simulated. Live errors never fall back to
simulated data; only ERCOT falls back, to its visibly labeled mock API.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sqlite3
import time
from collections.abc import Mapping
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import ercot, snowflake_mcp
from .documents import (
    DocumentIndex,
    document_settings,
    provider_label,
    search_terms,
    validated_limit,
)
from .models import Evidence, ResearchError, SourceStatus

DEFAULT_SEC_CIK = "1163165"
SOURCES = ("research", "snowflake", "rightangle", "weather", "financials", "ercot")
MAX_RESPONSE_BYTES = 20 * 1024 * 1024
_PROVIDERS = {
    "research": "uploaded documents",
    "snowflake": "Snowflake",
    "rightangle": "RightAngle read-only adapter",
    "weather": "Open-Meteo",
    "financials": "SEC companyfacts",
    "ercot": "ERCOT",
}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ResearchError("Source redirects are not permitted.")


def _fetch_json(url: str, headers: dict[str, str] | None = None) -> dict:
    request = Request(url, headers=headers or {}, method="GET")
    with build_opener(_NoRedirect()).open(request, timeout=20) as response:
        data = response.read(MAX_RESPONSE_BYTES + 1)
    if len(data) > MAX_RESPONSE_BYTES:
        raise ResearchError("Source response exceeds the 20 MiB limit.")
    result = json.loads(data)
    if not isinstance(result, dict):
        raise ResearchError("Source response must be a JSON object.")
    return result


def _aware(value: str) -> datetime:
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None or result.utcoffset() is None:
        raise ResearchError("Source observation timestamp must include a timezone.")
    return result


class SourceRegistry:
    def __init__(self, state_dir: Path, config: Mapping[str, str] | None = None):
        state_dir = Path(state_dir)
        state_dir.mkdir(parents=True, exist_ok=True)
        self.path = state_dir / "research.sqlite"
        # Snapshot configuration independently for each registry. An explicit
        # mapping (evaluation scenarios) replaces the process environment entirely.
        self.config = {
            key: value
            for key, value in (os.environ if config is None else config).items()
            if key.startswith("RESEARCH_")
            or key in {"FOUNDRY_PROJECT_ENDPOINT", "AZURE_SEARCH_API_KEY"}
        }
        self.documents = DocumentIndex(state_dir, self.config)
        self._ercot_token: tuple[str, float] | None = None
        self._ercot_fallback = ""
        self._modes = {
            source: self.config.get(f"RESEARCH_{source.upper()}_MODE", "simulated").strip().lower()
            for source in SOURCES
        }
        self._failures: dict[str, str] = {}
        self._fixture = self._load_fixture()
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS analytic_rows (
                source TEXT NOT NULL, id TEXT NOT NULL, observed_at TEXT NOT NULL,
                text TEXT NOT NULL, units TEXT NOT NULL, record TEXT NOT NULL,
                PRIMARY KEY (source, id))"""
            )
            for source in ("snowflake", "rightangle"):
                connection.executemany(
                    "INSERT OR IGNORE INTO analytic_rows VALUES (?, ?, ?, ?, ?, ?)",
                    [
                        (
                            source,
                            row["id"],
                            row["observed_at"],
                            row["text"],
                            row["units"],
                            json.dumps(row["record"]),
                        )
                        for row in self._fixture[source]
                    ],
                )

    @staticmethod
    def _load_fixture() -> dict:
        module_path = Path(__file__).resolve()
        fixture = module_path.with_name("data") / "synthetic.json"
        if not fixture.is_file():
            fixture = module_path.parents[3] / "fixtures" / "research" / "synthetic.json"
        try:
            return json.loads(fixture.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ResearchError("Public synthetic research fixtures are unavailable.") from None

    def _setting(self, source: str, name: str) -> str:
        return self.config.get(f"RESEARCH_{source.upper()}_{name}", "").strip()

    def _configuration(self, source: str) -> tuple[bool, str]:
        mode = self._modes[source]
        if source == "snowflake" and mode == "mcp":
            return snowflake_mcp.validate(
                *(self._setting(source, f"MCP_{key}") for key in ("URL", "TOKEN", "TOOL"))
            )
        if mode not in {"simulated", "live"} and not (source == "ercot" and mode == "mock"):
            return False, "Invalid mode; choose simulated or live."
        if source == "research":
            try:
                extractor, index = document_settings(self.config)
            except ResearchError as error:
                return False, str(error)
            if index == "foundry-iq":
                missing = [
                    name
                    for name in (
                        "RESEARCH_SEARCH_ENDPOINT",
                        "RESEARCH_SEARCH_STORAGE_RESOURCE_ID",
                    )
                    if not self.config.get(name, "").strip()
                ]
                if missing:
                    return False, f"RESEARCH_INDEX=foundry-iq requires {', '.join(missing)}."
                detail = (
                    "PDFs indexed by the custom Azure AI Search indexer (Document "
                    "Intelligence layout skill, APIM embeddings) and retrieved through the "
                    "Foundry IQ knowledge base; section citations, no page numbers; no local "
                    "fallback. Observation is retrieval time, not publication time; "
                )
            else:
                detail = (
                    f"Uploaded document text ({extractor} extraction); local lexical "
                    "retrieval, no OCR or embeddings. Observation is extraction time, not "
                    "publication time; "
                )
            detail += "publication/currentness unknown."
            if mode == "simulated":
                detail += (
                    " Simulated labels the local lab provider, not fabricated document content."
                )
            return True, detail
        if mode == "simulated":
            return True, "Public synthetic fixtures; not live market or enterprise data."
        if source == "ercot":
            return self._ercot_configuration()
        if source == "weather":
            try:
                lat = float(self._setting(source, "LATITUDE"))
                lon = float(self._setting(source, "LONGITUDE"))
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    raise ValueError
            except ValueError:
                return False, "Live weather requires fixed valid LATITUDE and LONGITUDE."
            return True, "Configured public Open-Meteo location; connectivity not yet verified."
        if source == "financials":
            cik = self._setting(source, "CIK") or DEFAULT_SEC_CIK
            agent = self._setting(source, "USER_AGENT")
            if (
                not re.fullmatch(r"\d{1,10}", cik)
                or not re.search(r"\S+@\S+\.\S+", agent)
                or "\n" in agent
                or "\r" in agent
            ):
                return False, "Live SEC requires numeric CIK and organization/contact USER_AGENT."
            return True, "Configured SEC public companyfacts; connectivity not yet verified."
        if source == "rightangle":
            try:
                endpoint = urlsplit(self._setting(source, "ENDPOINT"))
                endpoint.port
            except ValueError:
                return (
                    False,
                    "Live RightAngle requires a fixed HTTPS ENDPOINT with a valid host/port.",
                )
            token = self._setting(source, "TOKEN")
            if (
                endpoint.scheme != "https"
                or not endpoint.hostname
                or endpoint.username
                or endpoint.password
                or endpoint.query
                or endpoint.fragment
                or not token
                or "\n" in token
                or "\r" in token
            ):
                return False, "Live RightAngle requires a fixed HTTPS ENDPOINT and TOKEN."
            return True, (
                "Configured customer-approved read-only HTTPS adapter; "
                "enterprise approval/connectivity not verified."
            )
        required = ("ACCOUNT", "USER", "WAREHOUSE", "DATABASE", "SCHEMA", "ROLE")
        key_file = self._setting(source, "PRIVATE_KEY_FILE")
        if not all(self._setting(source, key) for key in required) or not (
            key_file or self._setting(source, "PASSWORD")
        ):
            return (
                False,
                "Live Snowflake requires explicit account, user, PRIVATE_KEY_FILE or "
                "PASSWORD, warehouse, database, schema and role.",
            )
        if key_file and not Path(key_file).is_file():
            return False, "Snowflake PRIVATE_KEY_FILE does not exist."
        for key in ("DATABASE", "SCHEMA", "ROLE", "WAREHOUSE"):
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", self._setting(source, key)):
                return (
                    False,
                    "Snowflake database, schema, role and warehouse must be simple identifiers.",
                )
        try:
            available = importlib.util.find_spec("snowflake.connector") is not None
        except (ModuleNotFoundError, ValueError):
            available = False
        if not available:
            return False, "Live Snowflake requires optional snowflake-connector-python."
        return True, "Configured read-only allowlist SELECT; enterprise connectivity not verified."

    def _ercot_api_settings(self) -> tuple[str, str, str, str] | None:
        values = [
            self._setting("ercot", key) for key in ("USERNAME", "PASSWORD", "SUBSCRIPTION_KEY")
        ]
        if not any(values):
            return None
        point = self._setting("ercot", "SETTLEMENT_POINT") or ercot.DEFAULT_SETTLEMENT_POINT
        if not all(values) or any("\n" in v or "\r" in v for v in values):
            raise ResearchError("Live ERCOT API requires USERNAME, PASSWORD and SUBSCRIPTION_KEY.")
        if not re.fullmatch(r"[A-Z0-9_]{1,40}", point):
            raise ResearchError("ERCOT SETTLEMENT_POINT must be a settlement point name.")
        return values[0], values[1], values[2], point

    def _ercot_web_settings(self) -> tuple[str, str] | None:
        agent = self._setting("ercot", "WEB_AGENT")
        if not agent:
            return None
        endpoint = self.config.get("FOUNDRY_PROJECT_ENDPOINT", "").strip()
        if not endpoint.startswith("https://"):
            raise ResearchError("ercot.com search requires an https FOUNDRY_PROJECT_ENDPOINT.")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}", agent):
            raise ResearchError("RESEARCH_ERCOT_WEB_AGENT must be a Foundry agent name.")
        if importlib.util.find_spec("azure.ai.projects") is None:
            raise ResearchError(
                'ercot.com search requires pip install -c requirements.lock -e ".[ercot-web]".'
            )
        return agent, endpoint

    def _ercot_configuration(self) -> tuple[bool, str]:
        if self._modes["ercot"] == "mock":
            return True, "Mock ERCOT Public API with synthetic responses; not real market data."
        try:
            api = self._ercot_api_settings()
            web = self._ercot_web_settings()
        except (ResearchError, ModuleNotFoundError, ValueError) as error:
            detail = str(error) if isinstance(error, ResearchError) else "ercot-web extra missing."
            return False, detail
        if self._ercot_fallback:
            detail = self._ercot_fallback
        elif api:
            detail = f"ERCOT Public API prices at {api[3]} and system demand"
        else:
            detail = "API credentials not set; using the mock ERCOT Public API (mode mock)"
        if web:
            detail += " plus ercot.com narrative search (no market figures)"
        return True, detail + "; live connectivity not yet verified."

    def notice(self, source: str) -> str:
        """Context the model needs to interpret this source's results, or ""."""

        if source != "ercot" or self._modes["ercot"] == "simulated":
            return ""
        point = self._setting("ercot", "SETTLEMENT_POINT") or ercot.DEFAULT_SETTLEMENT_POINT
        text = (
            f"ERCOT returns only the latest real-time price at {point} and the latest "
            "system-wide demand from the last two days; the query does not select other "
            "hubs, dates or history, so searching again returns the same records."
        )
        if self._ercot_fallback:
            text += " " + self._ercot_fallback + "."
        return text

    def _ercot_status_mode(self) -> str:
        mode = self._modes["ercot"]
        if mode != "live":
            return mode if mode == "mock" else "simulated"
        try:
            api = self._ercot_api_settings()
            web = self._ercot_web_settings()
        except (ResearchError, ModuleNotFoundError, ValueError):
            return "live"
        return "mock" if (not api or self._ercot_fallback) and not web else "live"

    def statuses(self) -> list[SourceStatus]:
        statuses = []
        for source in SOURCES:
            available, detail = self._configuration(source)
            if source in self._failures:
                available, detail = False, self._failures[source]
            statuses.append(
                SourceStatus(
                    source=source,
                    provider=self._provider(source),
                    mode=(
                        self._ercot_status_mode()
                        if source == "ercot"
                        else self._modes[source]
                        if self._modes[source] == "live"
                        or (source == "snowflake" and self._modes[source] == "mcp")
                        else "simulated"
                    ),
                    available=available,
                    detail=detail,
                )
            )
        return statuses

    def _provider(self, source: str) -> str:
        if source == "snowflake" and self._modes[source] == "mcp":
            return "Snowflake managed MCP (Cortex Search)"
        if source == "research":
            try:
                return provider_label(*document_settings(self.config))
            except ResearchError:
                return _PROVIDERS[source]
        return _PROVIDERS[source]

    def search(self, source: str, query: str, limit: int = 5) -> list[Evidence]:
        if source not in SOURCES:
            raise ResearchError("Unknown research source.")
        terms = search_terms(query)
        validated_limit(limit)
        try:
            configured, detail = self._configuration(source)
            if not configured:
                raise ResearchError(detail)
            if source == "research":
                results = [
                    item.model_copy(update={"mode": self._modes[source]})
                    for item in self.documents.search(query, limit)
                ]
            elif self._modes[source] == "simulated":
                results = self._simulated(source, terms, limit)
            else:
                results = getattr(self, f"_live_{source}")(query, terms, limit)
            self._failures.pop(source, None)
            return results
        except Exception as error:
            # Never expose connector errors, URLs, headers, or credential values.
            detail = (
                str(error)
                if isinstance(error, ResearchError)
                else (
                    f"{_PROVIDERS[source]} fetch failed ({type(error).__name__}); "
                    "no simulated fallback."
                )
            )
            self._failures[source] = detail
            raise ResearchError(detail) from None

    def _evidence(self, source: str, row: dict, citation: str, mode: str = "") -> Evidence:
        mode = mode or self._modes[source]
        return Evidence(
            id=f"{source}:{mode}:{row['id']}",
            source=source,
            provider="ERCOT Public API mock" if mode == "mock" else _PROVIDERS[source],
            mode=mode,
            observed_at=_aware(row["observed_at"]),
            citation=citation,
            text=row["text"],
            units=row.get("units", "not applicable"),
            record={str(key): str(value) for key, value in row.get("record", {}).items()},
        )

    def _simulated(self, source: str, terms: list[str], limit: int) -> list[Evidence]:
        if source in ("snowflake", "rightangle"):
            with closing(sqlite3.connect(self.path)) as connection, connection:
                connection.row_factory = sqlite3.Row
                connection.execute("PRAGMA query_only = ON")
                predicates = " OR ".join("lower(text) LIKE ?" for _ in terms) or "1"
                rows = connection.execute(
                    "SELECT id, observed_at, text, units, record FROM analytic_rows "
                    f"WHERE source = ? AND ({predicates}) ORDER BY id LIMIT ?",
                    [source, *(f"%{term}%" for term in terms), limit],
                ).fetchall()
                records = [{**dict(row), "record": json.loads(row["record"])} for row in rows]
        else:
            records = [
                row
                for row in self._fixture[source]
                if not terms or any(term in row["text"].lower() for term in terms)
            ][:limit]
        return [
            self._evidence(
                source,
                row,
                f"fixture://research/synthetic.json#{source}/{row['id']}",
            )
            for row in records
        ]

    def _live_weather(self, query: str, terms: list[str], limit: int) -> list[Evidence]:
        params = {
            "latitude": self._setting("weather", "LATITUDE"),
            "longitude": self._setting("weather", "LONGITUDE"),
            "current": "temperature_2m,precipitation,wind_speed_10m",
            "timezone": "UTC",
        }
        url = "https://api.open-meteo.com/v1/forecast?" + urlencode(params)
        data = _fetch_json(url)
        current = data["current"]
        units = data["current_units"]
        observed = _aware(
            current["time"]
            + ("+00:00" if not re.search(r"(Z|[+-]\d\d:\d\d)$", current["time"]) else "")
        )
        measurements = {
            key: str(current[key]) for key in ("temperature_2m", "precipitation", "wind_speed_10m")
        }
        return [
            self._evidence(
                "weather",
                {
                    "id": (
                        f"current:{params['latitude']}:{params['longitude']}:{observed.isoformat()}"
                    ),
                    "observed_at": observed.isoformat(),
                    "text": "Open-Meteo current weather: "
                    + "; ".join(
                        f"{key}={value} {units[key]}" for key, value in measurements.items()
                    ),
                    "units": "; ".join(str(units[key]) for key in measurements),
                    "record": {
                        **measurements,
                        "latitude": params["latitude"],
                        "longitude": params["longitude"],
                    },
                },
                url,
            )
        ]

    def _live_financials(self, query: str, terms: list[str], limit: int) -> list[Evidence]:
        cik = (self._setting("financials", "CIK") or DEFAULT_SEC_CIK).zfill(10)
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
        data = _fetch_json(url, {"User-Agent": self._setting("financials", "USER_AGENT")})
        results = []
        for taxonomy, facts in data["facts"].items():
            for name, fact in facts.items():
                label = str(fact.get("label", name))
                searchable = f"{name} {label} {fact.get('description', '')}".lower()
                if terms and not any(term in searchable for term in terms):
                    continue
                for unit, values in fact["units"].items():
                    if not values:
                        continue
                    row = max(
                        values, key=lambda value: (value.get("filed", ""), value.get("end", ""))
                    )
                    observed = datetime.fromisoformat(row["filed"]).replace(tzinfo=timezone.utc)
                    results.append(
                        self._evidence(
                            "financials",
                            {
                                "id": f"{cik}:{taxonomy}:{name}:{unit}:{row['accn']}",
                                "observed_at": observed.isoformat(),
                                "text": (
                                    f"{data.get('entityName', cik)}: "
                                    f"{label} {row['val']} {unit}; "
                                    f"period ending {row['end']}; filed {row['filed']}."
                                ),
                                "units": unit,
                                "record": {
                                    "cik": cik,
                                    "taxonomy": taxonomy,
                                    "fact": name,
                                    "value": str(row["val"]),
                                    "period_end": row["end"],
                                    "filed": row["filed"],
                                    "accession": row["accn"],
                                    "observed_at_basis": "filing date (UTC date precision)",
                                },
                            },
                            f"{url}#{taxonomy}/{name}/{row['accn']}",
                        )
                    )
                    if len(results) >= limit:
                        return results
        return results

    def _live_rightangle(self, query: str, terms: list[str], limit: int) -> list[Evidence]:
        endpoint = self._setting("rightangle", "ENDPOINT")
        data = _fetch_json(
            endpoint + "?" + urlencode({"query": " ".join(terms), "limit": limit}),
            {"Authorization": "Bearer " + self._setting("rightangle", "TOKEN")},
        )
        records = data["records"]
        if not isinstance(records, list) or len(records) > limit:
            raise ResearchError("RightAngle adapter returned more records than requested.")
        results = []
        for row in records:
            if not isinstance(row, dict) or len(row.get("text", "")) > 10000:
                raise ResearchError("RightAngle adapter returned an invalid record.")
            # Only fixed endpoint citations, never remote-supplied arbitrary URLs.
            results.append(self._evidence("rightangle", row, endpoint + "#" + str(row["id"])))
        return results

    def _live_ercot(self, query: str, terms: list[str], limit: int) -> list[Evidence]:
        results = []
        live = self._modes["ercot"] == "live"
        api = self._ercot_api_settings() if live else None
        snapshot = None
        if api:
            username, password, key, point = api
            stage = "sign-in"
            try:
                if self._ercot_token is None or self._ercot_token[1] < time.monotonic():
                    # ID tokens last one hour and cannot be refreshed; renew a little early.
                    self._ercot_token = (
                        ercot.token(username, password),
                        time.monotonic() + 3300,
                    )
                stage = "API request"
                headers = {
                    "Ocp-Apim-Subscription-Key": key,
                    "Authorization": "Bearer " + self._ercot_token[0],
                }
                snapshot = ercot.market_snapshot(_fetch_json, headers, point)
                self._ercot_fallback = ""
            except Exception as error:
                if stage == "API request" and getattr(error, "code", None) == 401:
                    # A rejected token is not reused; the next search signs in again.
                    self._ercot_token = None
                from .inference_errors import redact

                # Never expose credentials or URLs; the fallback is labeled mock.
                secrets = (username, password, key)
                if self._ercot_token:
                    secrets += (self._ercot_token[0],)
                self._ercot_fallback = (
                    redact(ercot.describe_failure(error, stage), secrets)
                    + "; using the mock ERCOT Public API (mode mock)"
                )
        if snapshot is not None:
            for row, url in snapshot:
                results.append(self._evidence("ercot", row, f"{url}#{row['id']}", "live"))
        else:
            mock = ercot.MockApi.load()
            point = (
                api[3]
                if api
                else (self._setting("ercot", "SETTLEMENT_POINT") or ercot.DEFAULT_SETTLEMENT_POINT)
            )
            for row, url in ercot.market_snapshot(mock.fetch, mock.headers, point, mock.today):
                citation = "mock://" + url.removeprefix("https://") + "#" + row["id"]
                row = {**row, "text": "Mock ERCOT Public API response: " + row["text"]}
                results.append(self._evidence("ercot", row, citation, "mock"))
        web = self._ercot_web_settings() if live else None
        if web and len(results) < limit:
            for row in ercot.search_notices(query, web[0], web[1], limit - len(results)):
                results.append(self._evidence("ercot", row, row["record"]["url"], "live"))
        return results[:limit]

    def _live_snowflake(self, query: str, terms: list[str], limit: int) -> list[Evidence]:
        if self._modes["snowflake"] == "mcp":
            return self._mcp_snowflake(query, limit)
        import snowflake.connector

        settings = {
            key.lower(): self._setting("snowflake", key)
            for key in ("ACCOUNT", "USER", "WAREHOUSE", "DATABASE", "SCHEMA", "ROLE")
        }
        key_file = self._setting("snowflake", "PRIVATE_KEY_FILE")
        if key_file:
            settings["private_key_file"] = key_file
            passphrase = self._setting("snowflake", "PRIVATE_KEY_FILE_PWD")
            if passphrase:
                settings["private_key_file_pwd"] = passphrase
        else:
            settings["password"] = self._setting("snowflake", "PASSWORD")
        connection = snowflake.connector.connect(
            **settings,
            login_timeout=20,
            network_timeout=20,
            session_parameters={"STATEMENT_TIMEOUT_IN_SECONDS": 20},
        )
        try:
            cursor = connection.cursor()
            try:
                predicates = " OR ".join("text ILIKE %s" for _ in terms) or "TRUE"
                # The table and projection are an allowlist template, not model SQL.
                cursor.execute(
                    "SELECT id, observed_at, text, units FROM RESEARCH_ANALYTICS "
                    f"WHERE ({predicates}) ORDER BY observed_at DESC LIMIT %s",
                    [*(f"%{term}%" for term in terms), limit],
                )
                rows = cursor.fetchmany(limit)
            finally:
                cursor.close()
        finally:
            connection.close()
        return [
            self._evidence(
                "snowflake",
                {
                    "id": str(row[0]),
                    "observed_at": row[1].isoformat() if isinstance(row[1], datetime) else row[1],
                    "text": str(row[2]),
                    "units": str(row[3]),
                },
                "snowflake://RESEARCH_ANALYTICS#" + str(row[0]),
            )
            for row in rows
        ]

    def _mcp_snowflake(self, query: str, limit: int) -> list[Evidence]:
        result = snowflake_mcp.call(
            *(self._setting("snowflake", f"MCP_{key}") for key in ("URL", "TOKEN", "TOOL")),
            query,
            limit,
        )
        evidence = []
        for row in snowflake_mcp.rows(result, limit):
            try:
                item = self._evidence(
                    "snowflake",
                    {**row, "record": {"tool": self._setting("snowflake", "MCP_TOOL")}},
                    "snowflake://RESEARCH_ANALYTICS#" + row["id"],
                    "live",
                )
            except ValueError:
                raise ResearchError(
                    "Snowflake MCP returned an invalid observed_at; it must be timezone-aware "
                    "ISO 8601."
                ) from None
            evidence.append(item.model_copy(update={"provider": self._provider("snowflake")}))
        return evidence
