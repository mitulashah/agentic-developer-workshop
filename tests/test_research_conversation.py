import asyncio
import hashlib
import json
from types import SimpleNamespace

import httpx
import pytest

from workshop_lab.research import conversation
from workshop_lab.research.azure_search import (
    API_VERSION,
    SEARCH_SCOPE,
    STORAGE_SCOPE,
    ResearchSearch,
    SearchPipeline,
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


STORAGE_ID = (
    "/subscriptions/0000/resourceGroups/rg/providers/Microsoft.Storage/storageAccounts/demostore"
)
CONTAINER_URL = "https://demostore.blob.core.windows.net/research-reports"
EMBEDDING_URL = "https://apim-demo.azure-api.net/foundry-apim/search-embedding"
EMBEDDING_APP = "api://6f3ed4ee-e178-4e10-90a0-7b14c3a888ce/.default"
AI_SERVICES = "https://foundry-demo.cognitiveservices.azure.com/"
SEARCH_ENV = {
    "RESEARCH_SEARCH_ENDPOINT": "https://demo.search.windows.net",
    "RESEARCH_SEARCH_STORAGE_RESOURCE_ID": STORAGE_ID,
    "RESEARCH_SEARCH_EMBEDDING_URL": EMBEDDING_URL,
    "RESEARCH_SEARCH_EMBEDDING_AUTH_RESOURCE_ID": EMBEDDING_APP,
    "RESEARCH_SEARCH_EMBEDDING_DIMENSIONS": "1536",
    "RESEARCH_SEARCH_AI_SERVICES_URL": AI_SERVICES,
    "RESEARCH_SEARCH_INDEX": "wells-standards-index",
    "RESEARCH_SEARCH_SKILLSET": "wells-standards-skillset",
    "RESEARCH_KNOWLEDGE_SOURCE": "wells-standards-ks",
}


def _search_transport(requests, retrieve_response=None, status=None):
    def respond(request):
        body = json.loads(request.content) if request.content.startswith(b"{") else None
        requests.append((request.method, request.url, dict(request.headers), body))
        if request.url.path.endswith("/retrieve"):
            return httpx.Response(200, json=retrieve_response or {"references": []})
        if request.url.path.endswith("/run"):
            return httpx.Response(status or 202)
        return httpx.Response(201, json={})

    return httpx.MockTransport(respond)


def _user_skillset():
    # The user's required skillset (etag dropped, chat-mangled `*` paths restored).
    sections = "/document/markdownDocument/*"
    pages = f"{sections}/pages/*"

    def field(name, source):
        return {"name": name, "source": source, "inputs": []}

    return {
        "skills": [
            {
                "@odata.type": "#Microsoft.Skills.Util.DocumentIntelligenceLayoutSkill",
                "name": "LayoutSkill",
                "description": "Extract markdown sections via Document Intelligence layout",
                "context": "/document",
                "outputMode": "oneToMany",
                "markdownHeaderDepth": "h2",
                "outputFormat": "markdown",
                "extractionOptions": [],
                "inputs": [field("file_data", "/document/file_data")],
                "outputs": [{"name": "markdown_document", "targetName": "markdownDocument"}],
            },
            {
                "@odata.type": "#Microsoft.Skills.Text.SplitSkill",
                "name": "SplitSkill",
                "description": "Split document content into chunks",
                "context": sections,
                "defaultLanguageCode": "en",
                "textSplitMode": "pages",
                "maximumPageLength": 5000,
                "pageOverlapLength": 500,
                "maximumPagesToTake": 0,
                "unit": "characters",
                "inputs": [field("text", f"{sections}/content")],
                "outputs": [{"name": "textItems", "targetName": "pages"}],
            },
            {
                "@odata.type": "#Microsoft.Skills.Custom.WebApiSkill",
                "name": "embed-content",
                "description": "Embed each chunk via the custom-skill embedding endpoint.",
                "context": pages,
                "uri": EMBEDDING_URL,
                "httpMethod": "POST",
                "timeout": "PT30S",
                "batchSize": 1,
                "authResourceId": EMBEDDING_APP,
                "inputs": [field("text", pages)],
                "outputs": [{"name": "vector", "targetName": "text_vector"}],
                "httpHeaders": {},
            },
        ],
        "cognitiveServices": {
            "@odata.type": "#Microsoft.Azure.Search.AIServicesByIdentity",
            "subdomainUrl": AI_SERVICES,
        },
        "indexProjections": {
            "selectors": [
                {
                    "targetIndexName": "wells-standards-index",
                    "parentKeyFieldName": "parent_id",
                    "sourceContext": pages,
                    "mappings": [
                        field("content", pages),
                        field("title", "/document/title"),
                        field("url", "/document/url"),
                        field("header_1", f"{sections}/sections/h1"),
                        field("header_2", f"{sections}/sections/h2"),
                        field("discipline", "/document/discipline"),
                        field("content_vector", f"{pages}/text_vector"),
                    ],
                }
            ],
            "parameters": {"projectionMode": "skipIndexingParentDocuments"},
        },
    }


def test_search_setup_creates_custom_indexer_pipeline_in_order():
    requests = []
    search = ResearchSearch.from_environment(
        {**SEARCH_ENV, "AZURE_SEARCH_API_KEY": "search-key"},
        transport=_search_transport(requests),
    )
    receipt = search.setup()
    assert receipt["auth"] == "api-key" and receipt["embedding_dimensions"] == 1536
    assert [(method, url.path) for method, url, _, _ in requests] == [
        ("PUT", "/datasources('research-blobs')"),
        ("PUT", "/indexes('wells-standards-index')"),
        ("PUT", "/skillsets('wells-standards-skillset')"),
        ("PUT", "/indexers('research-indexer')"),
        ("PUT", "/knowledgesources('wells-standards-ks')"),
        ("PUT", "/knowledgebases('research-kb')"),
    ]
    assert all(url.params["api-version"] == API_VERSION for _, url, _, _ in requests)
    assert all(headers["api-key"] == "search-key" for _, _, headers, _ in requests)
    source, index, skillset, indexer, knowledge_source, knowledge_base = [
        body for _, _, _, body in requests
    ]
    assert source["type"] == "azureblob"
    assert source["credentials"]["connectionString"] == f"ResourceId={STORAGE_ID};"
    assert source["container"] == {"name": "research-reports"}
    assert {key: value for key, value in skillset.items() if key in _user_skillset()} == (
        _user_skillset()
    )
    fields = {field["name"]: field for field in index["fields"]}
    assert list(fields) == [
        "id",
        "parent_id",
        "content",
        "title",
        "url",
        "header_1",
        "header_2",
        "discipline",
        "content_vector",
    ]
    assert fields["id"]["key"] and fields["id"]["analyzer"] == "keyword"
    assert fields["parent_id"]["filterable"]
    assert fields["content_vector"]["dimensions"] == 1536
    vectorizer = index["vectorSearch"]["vectorizers"][0]
    assert vectorizer["kind"] == "customWebApi"
    assert vectorizer["customWebApiParameters"]["uri"] == EMBEDDING_URL
    assert vectorizer["customWebApiParameters"]["authResourceId"] == EMBEDDING_APP
    profile = index["vectorSearch"]["profiles"][0]
    assert fields["content_vector"]["vectorSearchProfile"] == profile["name"]
    assert profile["vectorizer"] == vectorizer["name"]
    assert indexer["skillsetName"] == "wells-standards-skillset"
    assert indexer["parameters"]["configuration"]["allowSkillsetToReadFileData"] is True
    assert knowledge_source["kind"] == "searchIndex"
    parameters = knowledge_source["searchIndexParameters"]
    assert parameters["searchIndexName"] == "wells-standards-index"
    assert parameters["semanticConfigurationName"] == index["semantic"]["defaultConfiguration"]
    assert knowledge_base["knowledgeSources"] == [{"name": "wells-standards-ks"}]


def test_upload_document_writes_blob_metadata_and_runs_indexer():
    requests = []
    scopes = []
    search = ResearchSearch.from_environment(
        SEARCH_ENV,
        token_provider=lambda scope: scopes.append(scope) or f"token-for-{scope}",
        transport=_search_transport(requests, status=409),
    )
    file_hash = hashlib.sha256(b"%PDF-1.7").hexdigest()
    receipt = search.upload_document(b"%PDF-1.7", "report.pdf", file_hash)
    blob, run = requests
    assert blob[0] == "PUT" and str(blob[1]) == f"{CONTAINER_URL}/{file_hash}/report.pdf"
    headers = blob[2]
    assert headers["authorization"] == f"Bearer token-for-{STORAGE_SCOPE}"
    assert headers["x-ms-blob-type"] == "BlockBlob"
    assert headers["x-ms-meta-url"] == receipt["blob_url"]
    assert headers["x-ms-meta-title"] == "report.pdf"
    assert headers["x-ms-meta-discipline"] == "research"
    assert run[0] == "POST" and run[1].path == "/indexers('research-indexer')/run"
    assert run[2]["authorization"] == f"Bearer token-for-{SEARCH_SCOPE}"
    assert receipt["indexer_run"] == "already running"
    assert scopes == [STORAGE_SCOPE, SEARCH_SCOPE]
    with pytest.raises(ResearchError):
        search.upload_document(b"x", "../escape.pdf", file_hash)


def test_search_uses_entra_scope_and_rejects_bad_configuration():
    requests = []
    search = ResearchSearch.from_environment(
        SEARCH_ENV,
        token_provider=lambda scope: f"token-for-{scope}",
        transport=_search_transport(requests),
    )
    search.retrieve("storage", 3)
    assert requests[0][2]["authorization"] == f"Bearer token-for-{SEARCH_SCOPE}"
    body = requests[0][3]
    assert body["intents"] == [{"type": "semantic", "search": "storage"}]
    assert body["knowledgeSourceParams"][0]["knowledgeSourceName"] == "wells-standards-ks"
    assert body["knowledgeSourceParams"][0]["includeReferenceSourceData"] is True
    assert body["knowledgeSourceParams"][0]["maxOutputDocuments"] >= 50
    for endpoint in ("http://demo.search.windows.net", "https://attacker.example"):
        with pytest.raises(ResearchError):
            ResearchSearch(endpoint)
    with pytest.raises(ResearchError):
        ResearchSearch("https://demo.search.windows.net", index="Bad Index")
    for override in (
        {"RESEARCH_SEARCH_EMBEDDING_DIMENSIONS": ""},
        {"RESEARCH_SEARCH_EMBEDDING_URL": "http://apim-demo.azure-api.net/embed"},
        {"RESEARCH_SEARCH_EMBEDDING_AUTH_RESOURCE_ID": "https://evil.example"},
        {"RESEARCH_SEARCH_AI_SERVICES_URL": "https://attacker.example/"},
        {"RESEARCH_SEARCH_STORAGE_RESOURCE_ID": "demostore"},
    ):
        with pytest.raises(ResearchError):
            ResearchSearch.from_environment({**SEARCH_ENV, **override}).definitions()

    def failed_sign_in(scope):
        raise RuntimeError("credential detail")

    with pytest.raises(ResearchError, match="no fallback"):
        ResearchSearch.from_environment(
            SEARCH_ENV, token_provider=failed_sign_in, transport=_search_transport([])
        ).retrieve("storage", 1)
    with pytest.raises(ResearchError):
        ResearchSearch.from_environment({})


def _chunk(text="Gas storage rose 4%.", search_id="parent_pages_0"):
    file_hash = hashlib.sha256(text.encode()).hexdigest()
    return {
        "id": search_id,
        "parent_id": "parent",
        "content": text,
        "title": "report.pdf",
        "url": f"{CONTAINER_URL}/{file_hash}/report.pdf",
        "header_1": "Storage",
        "header_2": "Gulf",
        "discipline": "research",
    }


def test_verified_chunk_rejects_references_outside_the_container():
    chunk = verified_chunk(_chunk(), CONTAINER_URL)
    assert chunk["section"] == "Storage > Gulf" and chunk["name"] == "report.pdf"
    assert chunk["retrieved_at"].tzinfo is not None
    assert chunk["id"].startswith(f"document:{chunk['file_hash']}:s")
    other = "https://other.blob.core.windows.net/research-reports"
    assert (
        verified_chunk(
            {**_chunk(), "url": _chunk()["url"].replace(CONTAINER_URL, other)}, CONTAINER_URL
        )
        is None
    )
    assert verified_chunk({**_chunk(), "url": f"{CONTAINER_URL}/report.pdf"}, CONTAINER_URL) is None
    assert verified_chunk({**_chunk(), "content": "  "}, CONTAINER_URL) is None
    assert verified_chunk({"content": "missing fields"}, CONTAINER_URL) is None


class FakeSearch:
    def __init__(self, references=()):
        self.uploaded = []
        self.references = list(references)
        self.pipeline = SearchPipeline(storage_resource_id=STORAGE_ID)

    def upload_document(self, data, name, file_hash):
        self.uploaded.append((name, file_hash))
        return {"blob_url": f"{CONTAINER_URL}/{file_hash}/{name}", "indexer_run": "requested"}

    def retrieve(self, query, limit):
        return self.references[:limit]


def test_foundry_iq_ingest_uploads_pdf_and_cites_section_references(tmp_path):
    environ = {"RESEARCH_INDEX": "foundry-iq"}
    good = _chunk()
    forged = {**good, "url": "https://attacker.example/x/report.pdf"}
    search = FakeSearch([good, forged, good])
    index = DocumentIndex(tmp_path, environ, search=search)
    document = tmp_path / "report.pdf"
    document.write_bytes(b"%PDF-1.7 storage")
    receipt = index.ingest(document)
    assert receipt["retrieval"] == "foundry-iq" and receipt["chunks"] is None
    assert receipt["extractor"] == "document-layout-skill"
    assert search.uploaded == [("report.pdf", receipt["file_hash"])]
    evidence = index.search("storage")
    assert len(evidence) == 1
    assert "#section=Storage%20%3E%20Gulf&chunk=s" in evidence[0].citation
    assert evidence[0].record["retrieved_via"].startswith("Foundry IQ")
    assert "not available" in evidence[0].record["page"]
    assert "Foundry IQ knowledge base" in evidence[0].provider
    assert evidence[0].observed_at.tzinfo is not None
    note = tmp_path / "note.md"
    note.write_text("Storage note.", encoding="utf-8")
    with pytest.raises(ResearchError, match="PDF"):
        index.ingest(note)


def test_research_status_reports_foundry_iq_configuration(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_INDEX", "foundry-iq")
    monkeypatch.delenv("RESEARCH_SEARCH_ENDPOINT", raising=False)
    monkeypatch.delenv("RESEARCH_SEARCH_STORAGE_RESOURCE_ID", raising=False)
    status = next(s for s in SourceRegistry(tmp_path).statuses() if s.source == "research")
    assert not status.available
    monkeypatch.setenv("RESEARCH_SEARCH_ENDPOINT", "https://demo.search.windows.net")
    status = next(s for s in SourceRegistry(tmp_path).statuses() if s.source == "research")
    assert not status.available and "STORAGE_RESOURCE_ID" in status.detail
    monkeypatch.setenv("RESEARCH_SEARCH_STORAGE_RESOURCE_ID", STORAGE_ID)
    status = next(s for s in SourceRegistry(tmp_path).statuses() if s.source == "research")
    assert status.available
    assert "Document Intelligence" in status.provider
    assert "Foundry IQ" in status.provider
