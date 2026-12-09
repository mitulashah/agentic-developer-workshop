import json
import sqlite3
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from workshop_lab.research import sources
from workshop_lab.research.models import ResearchError
from workshop_lab.research.sources import SourceRegistry


@pytest.fixture(autouse=True)
def clean_research_env(monkeypatch):
    import os

    for key in os.environ:
        if key.startswith("RESEARCH_"):
            monkeypatch.delenv(key)


def test_independent_defaults_synthetic_sql_and_no_legacy_state(tmp_path):
    registry = SourceRegistry(tmp_path)
    statuses = registry.statuses()
    assert len(statuses) == 6
    assert all(item.mode == "simulated" and item.available for item in statuses)
    for source in sources.SOURCES[1:]:
        evidence = registry.search(source, "", 1)
        assert len(evidence) == 1
        assert evidence[0].mode == "simulated"
        assert "Synthetic" in evidence[0].text
        assert evidence[0].citation.startswith("fixture://")
        assert evidence[0].observed_at.utcoffset() is not None
    assert registry.search("snowflake", "gas")[0].record["long_exposure"] == "15000"
    for source in ("snowflake", "rightangle"):
        registry.search(source, "gas'; DROP TABLE analytic_rows; --")
        assert registry.search(source, "gas")
    with sqlite3.connect(tmp_path / "research.sqlite") as connection:
        assert connection.execute("SELECT COUNT(*) FROM analytic_rows").fetchone()[0] == 4
    assert not (tmp_path / "position.sqlite").exists()
    assert not (tmp_path / "supply-trading.sqlite").exists()
    assert not (tmp_path / "lab.sqlite").exists()


def test_modes_config_failures_and_research_index(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_WEATHER_MODE", "live")
    monkeypatch.setenv("RESEARCH_ERCOT_MODE", "live")
    monkeypatch.setenv("RESEARCH_ERCOT_USERNAME", "only-a-username")
    monkeypatch.setenv("RESEARCH_SNOWFLAKE_MODE", "wrong")
    registry = SourceRegistry(tmp_path)
    statuses = {status.source: status for status in registry.statuses()}
    assert not statuses["weather"].available
    assert not statuses["ercot"].available
    assert "SUBSCRIPTION_KEY" in statuses["ercot"].detail
    assert not statuses["snowflake"].available
    assert statuses["rightangle"].available
    with pytest.raises(ResearchError, match="LATITUDE"):
        registry.search("weather", "weather")
    with pytest.raises(ResearchError, match="ERCOT"):
        registry.search("ercot", "power")
    document = tmp_path / "public.txt"
    document.write_text("Synthetic research gas storage.", encoding="utf-8")
    registry.documents.ingest(document)
    local_evidence = registry.search("research", "storage")[0]
    assert local_evidence.source == "research"
    assert local_evidence.mode == "simulated"
    assert "actual document extraction" in local_evidence.record["content_origin"]
    assert local_evidence.record["publication_date"] == "unknown"
    assert "not fabricated" in statuses["research"].detail


def test_open_meteo_fixed_location_and_explicit_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_WEATHER_MODE", "live")
    monkeypatch.setenv("RESEARCH_WEATHER_LATITUDE", "29.76")
    monkeypatch.setenv("RESEARCH_WEATHER_LONGITUDE", "-95.37")
    fetch = Mock(
        return_value={
            "current": {
                "time": "2026-12-08T07:30",
                "temperature_2m": 12,
                "precipitation": 0,
                "wind_speed_10m": 8,
            },
            "current_units": {
                "temperature_2m": "°C",
                "precipitation": "mm",
                "wind_speed_10m": "km/h",
            },
        }
    )
    monkeypatch.setattr(sources, "_fetch_json", fetch)
    registry = SourceRegistry(tmp_path)
    evidence = registry.search("weather", "https://untrusted.invalid/")
    assert evidence[0].mode == "live"
    assert evidence[0].observed_at == datetime(2026, 12, 8, 7, 30, tzinfo=timezone.utc)
    assert evidence[0].record["temperature_2m"] == "12"
    url = fetch.call_args.args[0]
    assert url.startswith("https://api.open-meteo.com/v1/forecast?")
    assert "untrusted" not in url
    fetch.side_effect = OSError("DO NOT EXPOSE secret-token")
    with pytest.raises(ResearchError, match="no simulated fallback") as error:
        registry.search("weather", "gas")
    assert "secret-token" not in str(error.value)
    status = next(item for item in registry.statuses() if item.source == "weather")
    assert not status.available and "OSError" in status.detail
    fetch.side_effect = None
    registry.search("weather", "weather")
    assert next(item for item in registry.statuses() if item.source == "weather").available


def test_sec_public_url_filing_evidence_and_user_agent(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_FINANCIALS_MODE", "live")
    monkeypatch.setenv("RESEARCH_FINANCIALS_CIK", "123")
    monkeypatch.setenv("RESEARCH_FINANCIALS_USER_AGENT", "Public Workshop contact@example.org")
    fetch = Mock(
        return_value={
            "entityName": "Synthetic HTTP company",
            "facts": {
                "us-gaap": {
                    "Revenues": {
                        "label": "Revenue",
                        "units": {
                            "USD": [
                                {
                                    "val": 10,
                                    "filed": "2025-11-01",
                                    "end": "2025-09-30",
                                    "accn": "old",
                                },
                                {
                                    "val": 12,
                                    "filed": "2026-11-01",
                                    "end": "2026-09-30",
                                    "accn": "new",
                                },
                            ]
                        },
                    }
                }
            },
        }
    )
    monkeypatch.setattr(sources, "_fetch_json", fetch)
    evidence = SourceRegistry(tmp_path).search("financials", "revenue")[0]
    assert evidence.record["accession"] == "new"
    assert evidence.record["value"] == "12"
    assert evidence.units == "USD"
    assert evidence.mode == "live"
    assert (
        fetch.call_args.args[0] == "https://data.sec.gov/api/xbrl/companyfacts/CIK0000000123.json"
    )
    assert fetch.call_args.args[1]["User-Agent"] == "Public Workshop contact@example.org"


def test_sec_cik_defaults_when_unset(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_FINANCIALS_MODE", "live")
    monkeypatch.delenv("RESEARCH_FINANCIALS_CIK", raising=False)
    monkeypatch.setenv("RESEARCH_FINANCIALS_USER_AGENT", "Public Workshop contact@example.org")
    fetch = Mock(return_value={"entityName": "Synthetic", "facts": {}})
    monkeypatch.setattr(sources, "_fetch_json", fetch)
    SourceRegistry(tmp_path).search("financials", "revenue")
    assert (
        fetch.call_args.args[0] == "https://data.sec.gov/api/xbrl/companyfacts/CIK0001163165.json"
    )


def test_rightangle_fixed_authenticated_limited_readonly_adapter(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_RIGHTANGLE_MODE", "live")
    monkeypatch.setenv(
        "RESEARCH_RIGHTANGLE_ENDPOINT", "https://approved.example.org/research/positions"
    )
    monkeypatch.setenv("RESEARCH_RIGHTANGLE_TOKEN", "test-only-secret")
    fetch = Mock(
        return_value={
            "records": [
                {
                    "id": "demo",
                    "observed_at": "2026-12-08T07:00:00+00:00",
                    "text": "HTTP double gas position",
                    "units": "MMBtu",
                }
            ]
        }
    )
    monkeypatch.setattr(sources, "_fetch_json", fetch)
    registry = SourceRegistry(tmp_path)
    evidence = registry.search("rightangle", "gas", 1)[0]
    assert evidence.mode == "live"
    assert evidence.citation == "https://approved.example.org/research/positions#demo"
    assert fetch.call_args.args[1] == {"Authorization": "Bearer test-only-secret"}
    registry.search("rightangle", "gas'; DROP TABLE trades; --", 1)
    assert "%27" not in fetch.call_args.args[0]
    assert "%3B" not in fetch.call_args.args[0]
    assert "test-only-secret" not in json.dumps(
        [status.model_dump() for status in registry.statuses()]
    )
    fetch.return_value = {"records": [{}, {}]}
    with pytest.raises(ResearchError, match="more records than requested"):
        registry.search("rightangle", "gas", 1)
    assert not next(item for item in registry.statuses() if item.source == "rightangle").available


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://approved.example.org/positions",
        "https://user:password@approved.example.org/positions",
        "https://approved.example.org/positions?url=other",
        "https://approved.example.org/positions#fragment",
        "https://[not-an-ip]/positions",
        "https://approved.example.org:invalid/positions",
    ],
)
def test_rightangle_unsafe_endpoints_unavailable(tmp_path, monkeypatch, endpoint):
    monkeypatch.setenv("RESEARCH_RIGHTANGLE_MODE", "live")
    monkeypatch.setenv("RESEARCH_RIGHTANGLE_ENDPOINT", endpoint)
    monkeypatch.setenv("RESEARCH_RIGHTANGLE_TOKEN", "test")
    registry = SourceRegistry(tmp_path)
    with pytest.raises(ResearchError, match="fixed HTTPS"):
        registry.search("rightangle", "gas")


def test_snowflake_live_requires_credentials_and_allowlist_query(tmp_path, monkeypatch):
    import sys
    import types

    monkeypatch.setenv("RESEARCH_SNOWFLAKE_MODE", "live")
    registry = SourceRegistry(tmp_path / "missing")
    with pytest.raises(ResearchError, match="explicit"):
        registry.search("snowflake", "gas")
    for key in ("ACCOUNT", "USER", "PASSWORD", "WAREHOUSE", "DATABASE", "SCHEMA", "ROLE"):
        monkeypatch.setenv(f"RESEARCH_SNOWFLAKE_{key}", "SYNTHETIC")
    cursor = Mock()
    cursor.fetchmany.return_value = [
        ("demo", datetime(2026, 12, 8, tzinfo=timezone.utc), "Synthetic HTTP double gas", "MMBtu")
    ]
    connection = Mock()
    connection.cursor.return_value = cursor
    connector = types.ModuleType("snowflake.connector")
    connector.connect = Mock(return_value=connection)
    snowflake = types.ModuleType("snowflake")
    snowflake.connector = connector
    monkeypatch.setitem(sys.modules, "snowflake", snowflake)
    monkeypatch.setitem(sys.modules, "snowflake.connector", connector)
    monkeypatch.setattr(sources.importlib.util, "find_spec", lambda name: object())
    registry = SourceRegistry(tmp_path / "configured")
    assert registry.search("snowflake", "gas'; DROP TABLE x; --")[0].mode == "live"
    sql, parameters = cursor.execute.call_args.args
    assert sql.startswith("SELECT id, observed_at, text, units FROM RESEARCH_ANALYTICS ")
    assert "DROP" not in sql
    assert parameters[-1] == 5
    cursor.close.assert_called_once()
    connection.close.assert_called_once()
    assert connector.connect.call_args.kwargs["password"] == "SYNTHETIC"


def test_snowflake_live_key_pair_replaces_password(tmp_path, monkeypatch):
    import sys
    import types

    monkeypatch.setenv("RESEARCH_SNOWFLAKE_MODE", "live")
    for key in ("ACCOUNT", "USER", "WAREHOUSE", "DATABASE", "SCHEMA", "ROLE"):
        monkeypatch.setenv(f"RESEARCH_SNOWFLAKE_{key}", "SYNTHETIC")
    monkeypatch.setenv("RESEARCH_SNOWFLAKE_PRIVATE_KEY_FILE", str(tmp_path / "absent.p8"))
    monkeypatch.setattr(sources.importlib.util, "find_spec", lambda name: object())
    with pytest.raises(ResearchError, match="PRIVATE_KEY_FILE does not exist"):
        SourceRegistry(tmp_path / "missing-key").search("snowflake", "gas")
    key_file = tmp_path / "rsa_key.p8"
    key_file.write_text("synthetic", encoding="utf-8")
    monkeypatch.setenv("RESEARCH_SNOWFLAKE_PRIVATE_KEY_FILE", str(key_file))
    monkeypatch.setenv("RESEARCH_SNOWFLAKE_PRIVATE_KEY_FILE_PWD", "phrase")
    connection = Mock()
    connection.cursor.return_value.fetchmany.return_value = []
    connector = types.ModuleType("snowflake.connector")
    connector.connect = Mock(return_value=connection)
    snowflake = types.ModuleType("snowflake")
    snowflake.connector = connector
    monkeypatch.setitem(sys.modules, "snowflake", snowflake)
    monkeypatch.setitem(sys.modules, "snowflake.connector", connector)
    assert SourceRegistry(tmp_path / "key").search("snowflake", "gas") == []
    settings = connector.connect.call_args.kwargs
    assert settings["private_key_file"] == str(key_file)
    assert settings["private_key_file_pwd"] == "phrase"
    assert "password" not in settings


def test_query_and_limit_validation(tmp_path):
    registry = SourceRegistry(tmp_path)
    with pytest.raises(ResearchError, match="Unknown"):
        registry.search("private", "gas")
    with pytest.raises(ResearchError, match="limit"):
        registry.search("weather", "gas", 21)
    with pytest.raises(ResearchError, match="1,000"):
        registry.search("weather", "x" * 1001)


def test_transport_is_get_size_limited_and_disallows_redirects(monkeypatch):
    response = Mock()
    response.read.return_value = b'{"public": true}'
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    opener = Mock()
    opener.open.return_value = response
    monkeypatch.setattr(sources, "build_opener", Mock(return_value=opener))
    assert sources._fetch_json("https://api.open-meteo.com/v1/forecast") == {"public": True}
    assert opener.open.call_args.args[0].method == "GET"
    assert opener.open.call_args.kwargs["timeout"] == 20
    assert response.read.call_args.args[0] == sources.MAX_RESPONSE_BYTES + 1
    with pytest.raises(ResearchError, match="redirects"):
        sources._NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.invalid")


@pytest.mark.parametrize("checkout_present", [False, True])
def test_bundled_fixtures_resolve_without_checkout_and_take_precedence(
    tmp_path, monkeypatch, checkout_present
):
    module_path = tmp_path / "installed" / "workshop_lab" / "research" / "sources.py"
    bundled = module_path.with_name("data") / "synthetic.json"
    bundled.parent.mkdir(parents=True)
    bundled.write_text('{"origin": "bundled public synthetic"}', encoding="utf-8")
    if checkout_present:
        checkout = module_path.parents[3] / "fixtures" / "research" / "synthetic.json"
        checkout.parent.mkdir(parents=True)
        checkout.write_text('{"origin": "checkout public synthetic"}', encoding="utf-8")
    monkeypatch.setattr(sources, "__file__", str(module_path))
    assert SourceRegistry._load_fixture()["origin"] == "bundled public synthetic"


def test_fixture_checkout_fallback_and_invalid_bundle_is_explicit(tmp_path, monkeypatch):
    module_path = tmp_path / "src" / "workshop_lab" / "research" / "sources.py"
    checkout = module_path.parents[3] / "fixtures" / "research" / "synthetic.json"
    checkout.parent.mkdir(parents=True)
    checkout.write_text('{"origin": "checkout public synthetic"}', encoding="utf-8")
    monkeypatch.setattr(sources, "__file__", str(module_path))
    assert SourceRegistry._load_fixture()["origin"] == "checkout public synthetic"
    bundled = module_path.with_name("data") / "synthetic.json"
    bundled.parent.mkdir(parents=True)
    bundled.write_text("invalid JSON", encoding="utf-8")
    with pytest.raises(ResearchError, match="fixtures are unavailable"):
        SourceRegistry._load_fixture()
