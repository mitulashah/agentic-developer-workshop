import json
import os
from datetime import date
from types import SimpleNamespace

import pytest

from workshop_lab.research import ercot, sources
from workshop_lab.research.models import ResearchError
from workshop_lab.research.sources import SourceRegistry


@pytest.fixture(autouse=True)
def clean_research_env(monkeypatch):
    for key in list(os.environ):
        if key.startswith("RESEARCH_") or key == "FOUNDRY_PROJECT_ENDPOINT":
            monkeypatch.delenv(key)


def _live_credentials(monkeypatch):
    monkeypatch.setenv("RESEARCH_ERCOT_MODE", "live")
    monkeypatch.setenv("RESEARCH_ERCOT_USERNAME", "participant@example.com")
    monkeypatch.setenv("RESEARCH_ERCOT_PASSWORD", "secret-password")
    monkeypatch.setenv("RESEARCH_ERCOT_SUBSCRIPTION_KEY", "secret-key")


@pytest.mark.parametrize("mode", ["mock", "live"])
def test_mock_api_and_credential_free_live_fallback_are_labeled_mock(tmp_path, monkeypatch, mode):
    monkeypatch.setenv("RESEARCH_ERCOT_MODE", mode)
    registry = SourceRegistry(tmp_path)
    status = next(item for item in registry.statuses() if item.source == "ercot")
    assert status.available and status.mode == "mock"
    evidence = registry.search("ercot", "Texas power", 5)
    assert [item.units for item in evidence] == ["USD/MWh", "MW"]
    for item in evidence:
        assert item.mode == "mock" and item.id.startswith("ercot:mock:")
        assert item.citation.startswith("mock://api.ercot.com/api/public-reports/")
        assert item.text.startswith("Mock ERCOT Public API response:")
        assert item.observed_at.utcoffset() is not None
    assert evidence[0].record["settlement_point_price"] == "42.0"
    assert evidence[1].record["demand"] == "52000.0"


def test_live_api_uses_token_headers_and_fixed_report_templates(tmp_path, monkeypatch):
    _live_credentials(monkeypatch)
    calls = []
    mock = ercot.MockApi.load()

    def fetch(url, headers):
        calls.append((url, headers))
        return mock.fetch(url, headers)

    monkeypatch.setattr(ercot, "token", lambda username, password: "id-token")
    monkeypatch.setattr(sources, "_fetch_json", fetch)
    monkeypatch.setattr(ercot, "datetime", _FixedDatetime)
    evidence = SourceRegistry(tmp_path).search("ercot", "demand", 5)
    assert [item.mode for item in evidence] == ["live", "live"]
    assert evidence[0].id == "ercot:live:spp:HB_HOUSTON:2027-01-14:8:4"
    assert evidence[0].citation.startswith(f"{ercot.API_BASE}/{ercot.PRICE_REPORT}?")
    assert {url.split("?")[0] for url, _ in calls} == {
        f"{ercot.API_BASE}/{ercot.PRICE_REPORT}",
        f"{ercot.API_BASE}/{ercot.DEMAND_REPORT}",
    }
    assert all(
        headers == {"Ocp-Apim-Subscription-Key": "secret-key", "Authorization": "Bearer id-token"}
        for _, headers in calls
    )


def test_live_api_failure_falls_back_to_labeled_mock_without_leaking_secrets(tmp_path, monkeypatch):
    _live_credentials(monkeypatch)

    def failing_token(username, password):
        raise OSError("secret-password rejected at https://example.invalid")

    monkeypatch.setattr(ercot, "token", failing_token)
    registry = SourceRegistry(tmp_path)
    evidence = registry.search("ercot", "price", 5)
    assert evidence and all(item.mode == "mock" for item in evidence)
    status = next(item for item in registry.statuses() if item.source == "ercot")
    assert status.mode == "mock" and status.available
    assert "ERCOT sign-in failed (OSError): check network access" in status.detail
    assert "secret" not in status.detail and "example.invalid" not in status.detail


def test_live_api_error_text_is_redacted_before_reaching_the_model(tmp_path, monkeypatch):
    _live_credentials(monkeypatch)

    def failing_token(username, password):
        raise ResearchError("ERCOT rejected secret-password for key secret-key")

    monkeypatch.setattr(ercot, "token", failing_token)
    registry = SourceRegistry(tmp_path)
    assert all(item.mode == "mock" for item in registry.search("ercot", "price", 5))
    notice = registry.notice("ercot")
    assert "ERCOT sign-in failed: ERCOT rejected [redacted]" in notice
    assert "secret" not in notice
    status = next(item for item in registry.statuses() if item.source == "ercot")
    assert "secret" not in status.detail


@pytest.mark.parametrize(
    ("code", "stage", "expected"),
    [
        (400, "sign-in", "sign-in failed (HTTP 400): check RESEARCH_ERCOT_USERNAME"),
        (401, "API request", "(HTTP 401): check RESEARCH_ERCOT_SUBSCRIPTION_KEY"),
        (429, "API request", "(HTTP 429): rate limited"),
    ],
)
def test_live_api_http_failures_name_status_and_setting(
    tmp_path, monkeypatch, code, stage, expected
):
    from urllib.error import HTTPError

    _live_credentials(monkeypatch)

    def fail(*args):
        raise HTTPError("https://api.ercot.com/secret-key", code, "no", {}, None)

    if stage == "sign-in":
        monkeypatch.setattr(ercot, "token", fail)
    else:
        monkeypatch.setattr(ercot, "token", lambda username, password: "id-token")
        monkeypatch.setattr(sources, "_fetch_json", fail)
    registry = SourceRegistry(tmp_path)
    assert all(item.mode == "mock" for item in registry.search("ercot", "price", 5))
    notice = registry.notice("ercot")
    assert expected in notice and "using the mock ERCOT Public API" in notice
    assert "secret" not in notice and "api.ercot.com" not in notice
    if code == 401:
        assert registry._ercot_token is None


def test_token_posts_documented_password_grant():
    captured = {}

    class Response:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size):
            return self.body

    class ContextOpener:
        def open(self, request, timeout):
            captured["request"] = request
            return Response(json.dumps({"id_token": "abc"}).encode())

    assert ercot.token("user", "pass", opener=ContextOpener()) == "abc"
    request = captured["request"]
    assert request.full_url == ercot.TOKEN_URL and request.get_method() == "POST"
    body = request.data.decode()
    assert "grant_type=password" in body and f"client_id={ercot.CLIENT_ID}" in body
    assert "response_type=id_token" in body


def test_report_rows_handle_dst_and_hour_24():
    report = {
        "fields": [{"name": "deliveryDate"}, {"name": "timeEnding"}, {"name": "demand"}],
        "data": [["2026-11-01", "24:00", 40000.5]],
    }
    row = ercot.demand_evidence(ercot.rows(report)[0])
    assert row["observed_at"] == "2026-11-02T00:00:00-06:00"
    repeated = ercot.price_evidence(
        {
            "deliveryDate": "2026-11-01",
            "deliveryHour": 2,
            "deliveryInterval": 1,
            "settlementPointPrice": 20,
            "DSTFlag": True,
        },
        "HB_NORTH",
    )
    assert repeated["observed_at"] == "2026-11-01T01:15:00-06:00"
    with pytest.raises(ResearchError):
        ercot.rows({"fields": [{"name": "a"}], "data": [[1, 2]]})


def _response(*annotations):
    part = SimpleNamespace(annotations=list(annotations))
    return SimpleNamespace(output=[SimpleNamespace(content=[part])])


def test_web_search_returns_only_cited_ercot_narrative_without_figures():
    client = SimpleNamespace(
        responses=SimpleNamespace(
            create=lambda **kwargs: _response(
                SimpleNamespace(
                    type="url_citation",
                    url="https://www.ercot.com/news/release?id=1#top",
                    title="ERCOT  winter notice",
                ),
                SimpleNamespace(type="url_citation", url="https://example.com/fake", title="x"),
                SimpleNamespace(type="url_citation", url="http://ercot.com/insecure", title="y"),
                SimpleNamespace(type="file_citation", url="https://ercot.com/file", title="z"),
            )
        )
    )
    rows = ercot.search_notices("winter", "ercot-web-search", "https://unused", 5, client)
    assert len(rows) == 1
    row = rows[0]
    assert row["units"] == "not applicable"
    assert row["record"]["url"] == "https://www.ercot.com/news/release?id=1"
    assert row["record"]["title"] == "ERCOT winter notice"
    assert "not market data" in row["text"]
    assert not {"demand", "settlement_point_price", "value"} & set(row["record"])


def test_registry_adds_web_notices_in_live_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_ERCOT_MODE", "live")
    monkeypatch.setenv("RESEARCH_ERCOT_WEB_AGENT", "ercot-web-search")
    monkeypatch.setenv("FOUNDRY_PROJECT_ENDPOINT", "https://example.services.ai.azure.com/api")
    monkeypatch.setattr(sources.importlib.util, "find_spec", lambda name: object())
    notice = ercot.notice_evidence(
        "https://www.ercot.com/mktinfo",
        "Market information",
        ercot.datetime.now(ercot.timezone.utc),
    )
    monkeypatch.setattr(ercot, "search_notices", lambda *args: [notice])
    registry = SourceRegistry(tmp_path)
    status = next(item for item in registry.statuses() if item.source == "ercot")
    assert status.mode == "live" and "narrative search" in status.detail
    evidence = registry.search("ercot", "market notice", 5)
    assert [item.mode for item in evidence] == ["mock", "mock", "live"]
    assert evidence[2].citation == "https://www.ercot.com/mktinfo"
    assert evidence[2].units == "not applicable"


def test_create_web_agent_requires_settings_and_uses_custom_search_instance():
    with pytest.raises(ResearchError, match="RESEARCH_ERCOT_WEB_INSTANCE"):
        ercot.create_web_agent("https://x", "ercot-web-search", "gpt", "conn", "")
    created = {}
    project = SimpleNamespace(
        connections=SimpleNamespace(get=lambda name: SimpleNamespace(id=f"id-{name}")),
        agents=SimpleNamespace(
            create_version=lambda **kwargs: (
                created.update(kwargs) or SimpleNamespace(name=kwargs["agent_name"], version=3)
            )
        ),
    )
    pytest.importorskip("azure.ai.projects")
    result = ercot.create_web_agent("", "ercot-web-search", "gpt", "conn", "ercot-only", project)
    assert result == {"name": "ercot-web-search", "version": "3"}
    tool = created["definition"].tools[0]
    configuration = tool.bing_custom_search_preview.search_configurations[0]
    assert configuration.project_connection_id == "id-conn"
    assert configuration.instance_name == "ercot-only"


class _FixedDatetime(ercot.datetime):
    @classmethod
    def now(cls, tz=None):
        return cls.combine(date(2027, 1, 14), cls.min.time(), tzinfo=tz)
