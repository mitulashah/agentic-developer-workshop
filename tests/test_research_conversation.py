import asyncio
import hashlib
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

from workshop_lab.research import conversation
from workshop_lab.research.azure_search import (
    API_VERSION,
    SEARCH_SCOPE,
    ResearchSearch,
    search_key,
    verified_chunk,
)
from workshop_lab.research.conversation import (
    FoundryMemoryStore,
    LocalMemoryStore,
    ThreadStore,
    get_memory_store,
)
from workshop_lab.research.documents import DocumentIndex, azure_pages
from workshop_lab.research.models import ResearchAnswer, ResearchError, ResearchResult
from workshop_lab.research.sources import SourceRegistry


def _result(question, trace="1"):
    return ResearchResult(
        question=question,
        answer=ResearchAnswer(summary=f"Answer to {question}", evidence_ids=[], limitations=[]),
        evidence=[],
        sources=[],
        activity=[],
        trace_id=trace * 32,
        model_verified=False,
    )


def test_threads_persist_turns_and_reject_unsafe_ids(tmp_path):
    threads = ThreadStore(tmp_path)
    threads.append("thread-1", _result("first"))
    threads.append("thread-1", _result("second", "2"))
    loaded = ThreadStore(tmp_path).load("thread-1")
    assert [turn.question for turn in loaded] == ["first", "second"]
    assert loaded[1].trace_id == "2" * 32
    assert threads.list()[0]["turns"] == 2
    assert threads.load("unknown") == []
    with pytest.raises(ResearchError):
        threads.load("../escape")


def test_local_memory_is_scoped_limited_and_forgettable(tmp_path):
    mine = LocalMemoryStore(tmp_path, "analyst")
    other = LocalMemoryStore(tmp_path, "other")
    first = mine.add("Report power in MWh.")
    mine.add("Prefer ERCOT North hub.")
    other.add("Unrelated preference.")
    assert mine.recall("anything") == ["Report power in MWh.", "Prefer ERCOT North hub."]
    with pytest.raises(ResearchError):
        mine.add(" ")
    with pytest.raises(ResearchError):
        mine.add("x" * 501)
    assert mine.forget(first["id"]) == 1
    assert [item["text"] for item in mine.list()] == ["Prefer ERCOT North hub."]
    assert mine.forget(None) == 1
    assert mine.list() == []
    assert [item["text"] for item in other.list()] == ["Unrelated preference."]
    for index in range(49):
        other.add(f"note {index}")
    with pytest.raises(ResearchError, match="limited"):
        other.add("one too many")


def test_memory_settings_have_no_silent_fallback(tmp_path):
    assert isinstance(get_memory_store(tmp_path, {}), LocalMemoryStore)
    with pytest.raises(ResearchError, match="no local fallback"):
        get_memory_store(tmp_path, {"RESEARCH_MEMORY": "foundry"})
    with pytest.raises(ResearchError):
        get_memory_store(tmp_path, {"RESEARCH_MEMORY": "cloud"})
    with pytest.raises(ResearchError):
        get_memory_store(tmp_path, {"RESEARCH_MEMORY_SCOPE": "bad scope!"})


class FakeMemoryStores:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def begin_update_memories(self, **kwargs):
        self.calls.append(("update", kwargs))
        return SimpleNamespace(result=lambda: None)

    def search_memories(self, **kwargs):
        if self.fail:
            raise RuntimeError("secret detail")
        self.calls.append(("search", kwargs))
        item = SimpleNamespace(memory_id="m1", content="Prefer MWh.")
        return SimpleNamespace(memories=[SimpleNamespace(memory_item=item)])

    def delete_scope(self, **kwargs):
        self.calls.append(("delete", kwargs))


def test_foundry_memory_uses_scoped_store_calls_and_reports_failures():
    pytest.importorskip("azure.ai.projects")
    stores = FakeMemoryStores()
    memory = FoundryMemoryStore(
        "https://example.services.ai.azure.com/api/projects/p",
        "research-memory",
        "analyst",
        client=SimpleNamespace(beta=SimpleNamespace(memory_stores=stores)),
    )
    memory.add("Prefer MWh.")
    assert memory.recall("power") == ["Prefer MWh."]
    assert memory.list()[0]["id"] == "m1"
    with pytest.raises(ResearchError, match="--all"):
        memory.forget("m1")
    assert memory.forget(None) == 1
    kinds = [kind for kind, _ in stores.calls]
    assert kinds == ["update", "search", "search", "delete"]
    assert all(call["scope"] == "analyst" for _, call in stores.calls)
    assert stores.calls[0][1]["update_delay"] == 0
    failing = FoundryMemoryStore(
        "https://example",
        "store",
        "analyst",
        client=SimpleNamespace(beta=SimpleNamespace(memory_stores=FakeMemoryStores(fail=True))),
    )
    with pytest.raises(ResearchError) as error:
        failing.recall("power")
    assert "secret" not in str(error.value)


def test_ask_in_thread_passes_history_and_memories(tmp_path, monkeypatch):
    import workshop_lab.research.agent as agent

    seen = []

    async def research(question, state_dir, *, history=(), memories=()):
        seen.append(([turn.question for turn in history], list(memories)))
        return _result(question)

    monkeypatch.setattr(agent, "run_research", research)
    monkeypatch.delenv("RESEARCH_MEMORY", raising=False)
    monkeypatch.delenv("RESEARCH_MEMORY_SCOPE", raising=False)
    LocalMemoryStore(tmp_path, "workshop-user").add("Prefer MWh.")
    asyncio.run(conversation.ask_in_thread("one", tmp_path, "t1"))
    asyncio.run(conversation.ask_in_thread("two", tmp_path, "t1"))
    asyncio.run(conversation.ask_in_thread("three", tmp_path, "t1", use_memory=False))
    assert seen == [([], ["Prefer MWh."]), (["one"], ["Prefer MWh."]), (["one", "two"], [])]


class FakePoller:
    def __init__(self, value):
        self.value = value

    def result(self):
        return self.value


def _paragraph(page, content, role=None):
    region = [SimpleNamespace(page_number=page)] if page else []
    return SimpleNamespace(bounding_regions=region, role=role, content=content)


def test_document_intelligence_pages_skip_furniture_and_unpaged_text():
    pytest.importorskip("azure.ai.documentintelligence")
    result = SimpleNamespace(
        paragraphs=[
            _paragraph(1, "Header", "pageHeader"),
            _paragraph(1, "Gas storage rose."),
            _paragraph(2, "3", "pageNumber"),
            _paragraph(3, "Load forecast."),
            _paragraph(None, "Unpaged text"),
        ]
    )
    client = SimpleNamespace(begin_analyze_document=lambda *args, **kwargs: FakePoller(result))
    assert azure_pages(b"%PDF", "document-intelligence", client) == [
        "Gas storage rose.",
        "",
        "Load forecast.",
    ]

    def fail(*args, **kwargs):
        raise RuntimeError("endpoint secret")

    with pytest.raises(ResearchError, match="no local fallback") as error:
        azure_pages(b"%PDF", "document-intelligence", SimpleNamespace(begin_analyze_document=fail))
    assert "secret" not in str(error.value)


def test_content_understanding_pages_use_paragraph_spans():
    pytest.importorskip("azure.ai.contentunderstanding")
    span = SimpleNamespace
    content = SimpleNamespace(
        paragraphs=[
            SimpleNamespace(span=span(offset=0, length=5), role=None, content="Page one"),
            SimpleNamespace(span=span(offset=20, length=5), role="pageFooter", content="f"),
            SimpleNamespace(span=span(offset=30, length=5), role=None, content="Page two"),
        ],
        pages=[
            SimpleNamespace(page_number=1, spans=[span(offset=0, length=25)]),
            SimpleNamespace(page_number=2, spans=[span(offset=25, length=25)]),
        ],
        markdown="",
    )
    client = SimpleNamespace(
        begin_analyze_binary=lambda **kwargs: FakePoller(SimpleNamespace(contents=[content]))
    )
    assert azure_pages(b"%PDF", "content-understanding", client) == ["Page one", "Page two"]


def _search_transport(requests, retrieve_response=None):
    def respond(request):
        body = json.loads(request.content)
        requests.append((request.method, request.url, dict(request.headers), body))
        if request.url.path.endswith("/retrieve"):
            return httpx.Response(200, json=retrieve_response or {"references": []})
        return httpx.Response(201, json={})

    return httpx.MockTransport(respond)


def test_search_setup_and_upload_use_ga_api_and_api_key():
    requests = []
    search = ResearchSearch(
        "https://demo.search.windows.net/",
        api_key="search-key",
        transport=_search_transport(requests),
    )
    receipt = search.setup()
    assert receipt["auth"] == "api-key" and receipt["api_version"] == API_VERSION
    paths = [(method, url.path) for method, url, _, _ in requests]
    assert paths == [
        ("PUT", "/indexes('research-chunks')"),
        ("PUT", "/knowledgesources/research-ks"),
        ("PUT", "/knowledgebases('research-kb')"),
    ]
    assert all(url.params["api-version"] == API_VERSION for _, url, _, _ in requests)
    assert all(headers["api-key"] == "search-key" for _, _, headers, _ in requests)
    assert requests[2][3]["knowledgeSources"] == [{"name": "research-ks"}]
    requests.clear()
    assert search.upload([{"key": f"k{index}"} for index in range(501)]) == 501
    assert [len(body["value"]) for _, _, _, body in requests] == [500, 1]
    assert requests[0][3]["value"][0]["@search.action"] == "mergeOrUpload"


def test_search_uses_entra_scope_and_rejects_bad_configuration():
    requests = []
    scopes = []
    search = ResearchSearch(
        "https://demo.search.windows.net",
        token_provider=lambda: scopes.append(SEARCH_SCOPE) or "search-token",
        transport=_search_transport(requests),
    )
    search.retrieve("storage", 3)
    assert requests[0][2]["authorization"] == "Bearer search-token"
    body = requests[0][3]
    assert body["intents"] == [{"type": "semantic", "search": "storage"}]
    assert body["knowledgeSourceParams"][0]["includeReferenceSourceData"] is True
    assert body["knowledgeSourceParams"][0]["maxOutputDocuments"] >= 50
    for endpoint in ("http://demo.search.windows.net", "https://attacker.example"):
        with pytest.raises(ResearchError):
            ResearchSearch(endpoint)
    with pytest.raises(ResearchError):
        ResearchSearch("https://demo.search.windows.net", index="Bad Index")

    def failed_sign_in():
        raise RuntimeError("credential detail")

    with pytest.raises(ResearchError, match="no fallback"):
        ResearchSearch(
            "https://demo.search.windows.net",
            token_provider=failed_sign_in,
            transport=_search_transport([]),
        ).retrieve("storage", 1)
    with pytest.raises(ResearchError):
        ResearchSearch.from_environment({})


def _chunk(text="Gas storage rose 4%.", page=2, chunk=1):
    file_hash = hashlib.sha256(text.encode()).hexdigest()
    return {
        "key": search_key(file_hash, page, chunk),
        "evidence_id": f"document:{file_hash}:p{page}:c{chunk}",
        "file_hash": file_hash,
        "name": "report.pdf",
        "page": page,
        "chunk": chunk,
        "observed_at": "2026-01-05T00:00:00Z",
        "extractor": "document-intelligence",
        "content": text,
    }


def test_verified_chunk_rejects_inconsistent_source_data():
    assert verified_chunk(_chunk())["observed_at"].tzinfo is not None
    assert verified_chunk({**_chunk(), "evidence_id": "document:other:p1:c1"}) is None
    assert verified_chunk({**_chunk(), "key": "other"}) is None
    assert verified_chunk({**_chunk(), "observed_at": "2026-01-05T00:00:00"}) is None
    assert verified_chunk({**_chunk(), "file_hash": "short"}) is None
    assert verified_chunk({"content": "missing fields"}) is None


class FakeSearch:
    def __init__(self, references=()):
        self.uploaded = []
        self.references = list(references)

    def upload(self, chunks):
        self.uploaded.extend(chunks)
        return len(chunks)

    def retrieve(self, query, limit):
        return self.references[:limit]


def test_foundry_iq_index_uploads_chunks_and_cites_verified_references(tmp_path):
    environ = {"RESEARCH_INDEX": "foundry-iq"}
    good = _chunk()
    search = FakeSearch([good, {**good, "evidence_id": "forged"}])
    index = DocumentIndex(tmp_path, environ, search=search)
    document = tmp_path / "note.md"
    document.write_text("Storage note for the desk.", encoding="utf-8")
    receipt = index.ingest(document)
    assert receipt["retrieval"] == "foundry-iq" and receipt["extractor"] == "local"
    assert search.uploaded[0]["evidence_id"] == receipt["chunk_ids"][0]
    assert ":" not in search.uploaded[0]["key"]
    evidence = index.search("storage")
    assert [item.id for item in evidence] == [good["evidence_id"]]
    assert evidence[0].citation.endswith("report.pdf#page=2&chunk=1")
    assert evidence[0].record["retrieved_via"].startswith("Foundry IQ")
    assert "Foundry IQ knowledge base" in evidence[0].provider
    assert evidence[0].observed_at == datetime(2026, 1, 5, tzinfo=timezone.utc)


def test_research_status_reports_foundry_iq_configuration(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_INDEX", "foundry-iq")
    monkeypatch.delenv("RESEARCH_SEARCH_ENDPOINT", raising=False)
    status = next(s for s in SourceRegistry(tmp_path).statuses() if s.source == "research")
    assert not status.available
    monkeypatch.setenv("RESEARCH_SEARCH_ENDPOINT", "https://demo.search.windows.net")
    monkeypatch.setenv("RESEARCH_PDF_EXTRACTOR", "document-intelligence")
    status = next(s for s in SourceRegistry(tmp_path).statuses() if s.source == "research")
    assert status.available
    assert "Document Intelligence" in status.provider
    assert "Foundry IQ" in status.provider
