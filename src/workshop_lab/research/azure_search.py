"""Custom Azure AI Search pipeline plus Foundry IQ knowledge base for research PDFs.

Blob data source -> custom indexer -> skillset (Document Intelligence layout markdown,
SplitSkill pages, Web API embeddings through APIM) -> custom index projected per chunk
-> searchIndex knowledge source -> knowledge base. REST api-version 2026-10-01 (GA).

The search service's managed identity reads the blobs, calls Document Intelligence
(AIServicesByIdentity) and gets tokens for the APIM embedding app (authResourceId).
Retrieved content is untrusted data; evidence is only built from references whose
source data points at a content-addressed blob in the configured container.
"""

from __future__ import annotations

import hashlib
import os
import re
from datetime import datetime, timezone
from urllib.parse import quote, urlparse

import httpx

from .models import ResearchError

API_VERSION = "2026-10-01"
STORAGE_API_VERSION = "2025-01-05"
SEARCH_SCOPE = "https://search.azure.com/.default"
STORAGE_SCOPE = "https://storage.azure.com/.default"
SEMANTIC_CONFIGURATION = "research-semantic"
VECTOR_PROFILE = "research-vector-profile"
VECTOR_ALGORITHM = "research-hnsw"
VECTORIZER = "research-apim-vectorizer"
MIN_SOURCE_DOCUMENTS = 50
INDEX_FIELDS = (
    "id",
    "parent_id",
    "content",
    "title",
    "url",
    "header_1",
    "header_2",
    "discipline",
)
DEFAULT_NAMES = {
    "data_source": "research-blobs",
    "index": "research-index",
    "skillset": "research-skillset",
    "indexer": "research-indexer",
    "knowledge_source": "research-ks",
    "knowledge_base": "research-kb",
}
NAME_VARIABLES = {
    "data_source": "RESEARCH_SEARCH_DATA_SOURCE",
    "index": "RESEARCH_SEARCH_INDEX",
    "skillset": "RESEARCH_SEARCH_SKILLSET",
    "indexer": "RESEARCH_SEARCH_INDEXER",
    "knowledge_source": "RESEARCH_KNOWLEDGE_SOURCE",
    "knowledge_base": "RESEARCH_KNOWLEDGE_BASE",
}
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,126}[a-z0-9]$")
_CONTAINER = re.compile(r"^[a-z0-9](?!.*--)[a-z0-9-]{1,61}[a-z0-9]$")
_STORAGE_ID = re.compile(
    r"^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/Microsoft\.Storage/"
    r"storageAccounts/([a-z0-9]{3,24})$",
    re.IGNORECASE,
)
_AUTH_RESOURCE = re.compile(r"^(api://[A-Za-z0-9._-]+(/\.default)?|[0-9a-fA-F-]{36}/\.default)$")
_DISCIPLINE = re.compile(r"^[A-Za-z0-9 _.-]{1,64}$")
_BLOB_PATH = re.compile(r"^([0-9a-f]{64})/([A-Za-z0-9._-]{1,120})$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")


def _service_message(response: httpx.Response) -> str:
    """Return Azure's own error message, trimmed, so setup failures are diagnosable."""
    try:
        error = response.json().get("error") or {}
        message = str(error.get("message") or "")
    except (ValueError, AttributeError):
        return ""
    message = _CONTROL.sub(" ", message).strip()
    return f": {message[:300]}" if message else ""


def _name(value: str, variable: str) -> str:
    value = value.strip()
    if not _NAME.match(value):
        raise ResearchError(f"{variable} must be lowercase letters, digits and dashes.")
    return value


def _https(value: str, variable: str, hosts: tuple[str, ...] = ()) -> str:
    parsed = urlparse(value.strip())
    host = parsed.hostname or ""
    if parsed.scheme != "https" or not host or (hosts and not host.endswith(hosts)):
        allowed = f" on {' or '.join('*' + host for host in hosts)}" if hosts else ""
        raise ResearchError(f"{variable} must be an https URL{allowed}.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ResearchError(f"{variable} must not contain credentials, a query or a fragment.")
    return value.strip()


class SearchPipeline:
    """Validated settings for the custom indexer pipeline; each part is checked on use."""

    def __init__(
        self,
        *,
        storage_resource_id: str = "",
        container: str = "research-reports",
        embedding_url: str = "",
        embedding_auth_resource_id: str = "",
        embedding_dimensions: int | str | None = None,
        ai_services_url: str = "",
        discipline: str = "research",
    ):
        self.storage_resource_id = storage_resource_id.strip()
        self.container = container.strip()
        self.embedding_url = embedding_url.strip()
        self.embedding_auth_resource_id = embedding_auth_resource_id.strip()
        self.embedding_dimensions = embedding_dimensions
        self.ai_services_url = ai_services_url.strip()
        self.discipline = discipline.strip()

    def storage(self) -> tuple[str, str]:
        """Return the blob endpoint and container, validating both."""
        match = _STORAGE_ID.match(self.storage_resource_id)
        if not match:
            raise ResearchError(
                "RESEARCH_SEARCH_STORAGE_RESOURCE_ID must be a storage account resource ID "
                "(/subscriptions/.../providers/Microsoft.Storage/storageAccounts/<name>)."
            )
        if not _CONTAINER.match(self.container):
            raise ResearchError("RESEARCH_SEARCH_STORAGE_CONTAINER must be a valid container name.")
        return f"https://{match.group(1).lower()}.blob.core.windows.net", self.container

    def container_url(self) -> str:
        endpoint, container = self.storage()
        return f"{endpoint}/{container}"

    def validated_discipline(self) -> str:
        if not _DISCIPLINE.match(self.discipline):
            raise ResearchError(
                "RESEARCH_SEARCH_DISCIPLINE must be 1-64 letters, digits, spaces, '.', '_' or '-'."
            )
        return self.discipline

    def embedding(self) -> tuple[str, str, int]:
        url = _https(self.embedding_url, "RESEARCH_SEARCH_EMBEDDING_URL")
        if not _AUTH_RESOURCE.match(self.embedding_auth_resource_id):
            raise ResearchError(
                "RESEARCH_SEARCH_EMBEDDING_AUTH_RESOURCE_ID must be api://<app-id>, "
                "<app-id>/.default or api://<app-id>/.default."
            )
        try:
            dimensions = int(str(self.embedding_dimensions).strip())
        except (TypeError, ValueError):
            dimensions = 0
        if not 2 <= dimensions <= 16000:
            raise ResearchError(
                "RESEARCH_SEARCH_EMBEDDING_DIMENSIONS must be the embedding model's vector size."
            )
        return url, self.embedding_auth_resource_id, dimensions

    def ai_services(self) -> str:
        url = _https(
            self.ai_services_url,
            "RESEARCH_SEARCH_AI_SERVICES_URL",
            (".cognitiveservices.azure.com", ".services.ai.azure.com"),
        )
        return url if url.endswith("/") else f"{url}/"


def _web_api(url: str, auth_resource_id: str) -> dict:
    return {
        "uri": url,
        "httpMethod": "POST",
        "timeout": "PT30S",
        "authResourceId": auth_resource_id,
        "httpHeaders": {},
    }


def data_source_definition(name: str, pipeline: SearchPipeline) -> dict:
    pipeline.storage()
    return {
        "name": name,
        "type": "azureblob",
        # ResourceId connection: the search service's managed identity reads the blobs.
        "credentials": {"connectionString": f"ResourceId={pipeline.storage_resource_id};"},
        "container": {"name": pipeline.container},
    }


def index_definition(name: str, pipeline: SearchPipeline) -> dict:
    url, auth_resource_id, dimensions = pipeline.embedding()
    text = {"type": "Edm.String", "searchable": True, "retrievable": True}
    keyword = {"type": "Edm.String", "filterable": True, "retrievable": True}
    return {
        "name": name,
        "fields": [
            # Index projections need a searchable string key with the keyword analyzer.
            {**text, "name": "id", "key": True, "analyzer": "keyword", "filterable": True},
            {**keyword, "name": "parent_id"},
            {**text, "name": "content"},
            {**text, "name": "title"},
            {**keyword, "name": "url"},
            {**text, "name": "header_1"},
            {**text, "name": "header_2"},
            {**keyword, "name": "discipline", "facetable": True},
            {
                "name": "content_vector",
                "type": "Collection(Edm.Single)",
                "searchable": True,
                "retrievable": False,
                "dimensions": dimensions,
                "vectorSearchProfile": VECTOR_PROFILE,
            },
        ],
        "vectorSearch": {
            "algorithms": [{"name": VECTOR_ALGORITHM, "kind": "hnsw"}],
            "profiles": [
                {"name": VECTOR_PROFILE, "algorithm": VECTOR_ALGORITHM, "vectorizer": VECTORIZER}
            ],
            # Query vectors come from the same APIM embedding model as indexed chunks.
            "vectorizers": [
                {
                    "name": VECTORIZER,
                    "kind": "customWebApi",
                    "customWebApiParameters": _web_api(url, auth_resource_id),
                }
            ],
        },
        "semantic": {
            "defaultConfiguration": SEMANTIC_CONFIGURATION,
            "configurations": [
                {
                    "name": SEMANTIC_CONFIGURATION,
                    "prioritizedFields": {
                        "titleField": {"fieldName": "title"},
                        "prioritizedContentFields": [{"fieldName": "content"}],
                        "prioritizedKeywordsFields": [
                            {"fieldName": "header_1"},
                            {"fieldName": "header_2"},
                        ],
                    },
                }
            ],
        },
    }


def _input(name: str, source: str) -> dict:
    return {"name": name, "source": source, "inputs": []}


def skillset_definition(name: str, index: str, pipeline: SearchPipeline) -> dict:
    url, auth_resource_id, _ = pipeline.embedding()
    sections = "/document/markdownDocument/*"
    pages = f"{sections}/pages/*"
    return {
        "name": name,
        "description": f"Skillset for knowledge source on index '{index}'",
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
                "inputs": [_input("file_data", "/document/file_data")],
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
                "inputs": [_input("text", f"{sections}/content")],
                "outputs": [{"name": "textItems", "targetName": "pages"}],
            },
            {
                "@odata.type": "#Microsoft.Skills.Custom.WebApiSkill",
                "name": "embed-content",
                "description": "Embed each chunk via the custom-skill embedding endpoint.",
                "context": pages,
                "batchSize": 1,
                **_web_api(url, auth_resource_id),
                "inputs": [_input("text", pages)],
                "outputs": [{"name": "vector", "targetName": "text_vector"}],
            },
        ],
        "cognitiveServices": {
            "@odata.type": "#Microsoft.Azure.Search.AIServicesByIdentity",
            "subdomainUrl": pipeline.ai_services(),
        },
        "indexProjections": {
            "selectors": [
                {
                    "targetIndexName": index,
                    "parentKeyFieldName": "parent_id",
                    "sourceContext": pages,
                    "mappings": [
                        _input("content", pages),
                        _input("title", "/document/title"),
                        _input("url", "/document/url"),
                        _input("header_1", f"{sections}/sections/h1"),
                        _input("header_2", f"{sections}/sections/h2"),
                        _input("discipline", "/document/discipline"),
                        _input("content_vector", f"{pages}/text_vector"),
                    ],
                }
            ],
            "parameters": {"projectionMode": "skipIndexingParentDocuments"},
        },
    }


def indexer_definition(name: str, data_source: str, index: str, skillset: str) -> dict:
    return {
        "name": name,
        "dataSourceName": data_source,
        "targetIndexName": index,
        "skillsetName": skillset,
        "parameters": {
            "configuration": {
                "dataToExtract": "contentAndMetadata",
                "parsingMode": "default",
                # Creates /document/file_data for the Document Layout skill.
                "allowSkillsetToReadFileData": True,
            }
        },
        # title, url and discipline come from blob metadata set by `research ingest`.
        "fieldMappings": [],
    }


def knowledge_source_definition(name: str, index: str) -> dict:
    return {
        "name": name,
        "kind": "searchIndex",
        "description": f"Custom index '{index}' built by the research indexer pipeline.",
        "searchIndexParameters": {
            "searchIndexName": index,
            "semanticConfigurationName": SEMANTIC_CONFIGURATION,
            "sourceDataFields": [{"name": field} for field in INDEX_FIELDS],
        },
    }


def knowledge_base_definition(name: str, knowledge_source: str) -> dict:
    return {
        "name": name,
        "knowledgeSources": [{"name": knowledge_source}],
        "retrievalReasoningEffort": {"kind": "minimal"},
        "outputMode": "extractiveData",
    }


class ResearchSearch:
    def __init__(
        self,
        endpoint: str,
        *,
        pipeline: SearchPipeline | None = None,
        api_key: str | None = None,
        token_provider=None,
        transport: httpx.BaseTransport | None = None,
        **names: str,
    ):
        parsed = urlparse(endpoint.strip())
        if parsed.scheme != "https" or not (parsed.hostname or "").endswith(".search.windows.net"):
            raise ResearchError(
                "RESEARCH_SEARCH_ENDPOINT must be https://<service>.search.windows.net."
            )
        unknown = set(names) - set(DEFAULT_NAMES)
        if unknown:
            raise TypeError(f"Unknown search resource names: {', '.join(sorted(unknown))}")
        self.endpoint = f"https://{parsed.hostname}"
        self.names = {
            key: _name(names.get(key) or default, NAME_VARIABLES[key])
            for key, default in DEFAULT_NAMES.items()
        }
        self.index = self.names["index"]
        self.knowledge_source = self.names["knowledge_source"]
        self.knowledge_base = self.names["knowledge_base"]
        self.pipeline = pipeline or SearchPipeline()
        self._api_key = api_key or None
        # token_provider(scope) -> bearer token; defaults to DefaultAzureCredential.
        self._token_provider = token_provider
        self._transport = transport

    @classmethod
    def from_environment(cls, environ=None, **kwargs) -> ResearchSearch:
        environ = os.environ if environ is None else environ
        endpoint = environ.get("RESEARCH_SEARCH_ENDPOINT", "").strip()
        if not endpoint:
            raise ResearchError("RESEARCH_INDEX=foundry-iq requires RESEARCH_SEARCH_ENDPOINT.")
        pipeline = SearchPipeline(
            storage_resource_id=environ.get("RESEARCH_SEARCH_STORAGE_RESOURCE_ID", ""),
            container=environ.get("RESEARCH_SEARCH_STORAGE_CONTAINER", "") or "research-reports",
            embedding_url=environ.get("RESEARCH_SEARCH_EMBEDDING_URL", ""),
            embedding_auth_resource_id=environ.get(
                "RESEARCH_SEARCH_EMBEDDING_AUTH_RESOURCE_ID", ""
            ),
            embedding_dimensions=environ.get("RESEARCH_SEARCH_EMBEDDING_DIMENSIONS"),
            ai_services_url=environ.get("RESEARCH_SEARCH_AI_SERVICES_URL", ""),
            discipline=environ.get("RESEARCH_SEARCH_DISCIPLINE", "") or "research",
        )
        names = {key: environ.get(variable, "") for key, variable in NAME_VARIABLES.items()}
        return cls(
            endpoint,
            pipeline=pipeline,
            api_key=environ.get("AZURE_SEARCH_API_KEY", "").strip() or None,
            **names,
            **kwargs,
        )

    @property
    def auth(self) -> str:
        return "api-key" if self._api_key else "entra"

    def _token(self, scope: str, service: str) -> str:
        if self._token_provider is None:
            try:
                from azure.identity import DefaultAzureCredential
            except ImportError:
                raise ResearchError(
                    "Install azure-identity for Entra sign-in to Azure AI Search and Storage."
                ) from None
            credential = DefaultAzureCredential()
            self._token_provider = lambda requested: credential.get_token(requested).token
        try:
            return self._token_provider(scope)
        except Exception as error:
            raise ResearchError(
                f"{service} sign-in failed ({type(error).__name__}); no fallback."
            ) from None

    def _headers(self) -> dict:
        if self._api_key:
            return {"api-key": self._api_key}
        return {"Authorization": f"Bearer {self._token(SEARCH_SCOPE, 'Azure AI Search')}"}

    def _send(self, base_url: str, service: str, method: str, path: str, **kwargs):
        try:
            with httpx.Client(
                base_url=base_url,
                transport=self._transport,
                timeout=60,
                follow_redirects=False,
            ) as client:
                return client.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            raise ResearchError(
                f"{service} request failed ({type(error).__name__}); no fallback."
            ) from None

    def _request(self, method: str, path: str, body: dict | None = None, ok=()) -> dict:
        response = self._send(
            self.endpoint,
            "Azure AI Search",
            method,
            path,
            params={"api-version": API_VERSION},
            json=body,
            headers=self._headers(),
        )
        if response.status_code >= 300 and response.status_code not in ok:
            raise ResearchError(
                f"Azure AI Search returned HTTP {response.status_code} for "
                f"{path.split('(')[0]}{_service_message(response)}"
            )
        if response.status_code in ok or not response.content:
            return {"status_code": response.status_code}
        return response.json()

    def definitions(self, include_knowledge_base: bool = True) -> list[tuple[str, dict]]:
        """Return (path, body) for each resource, in dependency order."""
        n = self.names
        pipeline = self.pipeline
        definitions = [
            (
                f"/datasources('{quote(n['data_source'])}')",
                data_source_definition(n["data_source"], pipeline),
            ),
            (f"/indexes('{quote(n['index'])}')", index_definition(n["index"], pipeline)),
            (
                f"/skillsets('{quote(n['skillset'])}')",
                skillset_definition(n["skillset"], n["index"], pipeline),
            ),
            (
                f"/indexers('{quote(n['indexer'])}')",
                indexer_definition(n["indexer"], n["data_source"], n["index"], n["skillset"]),
            ),
            (
                f"/knowledgesources('{quote(n['knowledge_source'])}')",
                knowledge_source_definition(n["knowledge_source"], n["index"]),
            ),
            (
                f"/knowledgebases('{quote(n['knowledge_base'])}')",
                knowledge_base_definition(n["knowledge_base"], n["knowledge_source"]),
            ),
        ]
        return definitions if include_knowledge_base else definitions[:-1]

    def setup(self, include_knowledge_base: bool = True) -> dict:
        """Create or update every resource; PUT is idempotent, so reruns are safe."""
        definitions = self.definitions(include_knowledge_base)
        for path, body in definitions:
            self._request("PUT", path, body)
        names = dict(self.names)
        if not include_knowledge_base:
            names.pop("knowledge_base")
        return {
            **names,
            "container": self.pipeline.container,
            "embedding_dimensions": definitions[1][1]["fields"][-1]["dimensions"],
            "api_version": API_VERSION,
            "auth": self.auth,
        }

    def upload_document(self, data: bytes, name: str, file_hash: str) -> dict:
        """Upload a PDF to the indexer's container, then request an indexer run."""
        if not re.fullmatch(r"[0-9a-f]{64}", file_hash) or not _BLOB_PATH.match(
            f"{file_hash}/{name}"
        ):
            raise ResearchError("Document name or hash is not valid for blob storage.")
        endpoint, container = self.pipeline.storage()
        discipline = self.pipeline.validated_discipline()
        blob = f"{container}/{file_hash}/{name}"
        url = f"{endpoint}/{blob}"
        response = self._send(
            endpoint,
            "Azure Storage",
            "PUT",
            f"/{blob}",
            content=data,
            headers={
                "Authorization": f"Bearer {self._token(STORAGE_SCOPE, 'Azure Storage')}",
                "x-ms-version": STORAGE_API_VERSION,
                "x-ms-blob-type": "BlockBlob",
                "Content-Type": "application/pdf",
                # The skillset projects these as /document/title, /document/url and
                # /document/discipline.
                "x-ms-meta-title": name,
                "x-ms-meta-url": url,
                "x-ms-meta-discipline": discipline,
                "x-ms-meta-sha256": file_hash,
            },
        )
        if response.status_code >= 300:
            raise ResearchError(f"Azure Storage returned HTTP {response.status_code} for upload.")
        run = self.run_indexer()
        return {"blob_url": url, "indexer": self.names["indexer"], "indexer_run": run}

    def run_indexer(self) -> str:
        result = self._request(
            "POST", f"/indexers('{quote(self.names['indexer'])}')/run", ok=(409,)
        )
        # 409: a run is in progress; blob change detection picks the file up next run.
        return "already running" if result.get("status_code") == 409 else "requested"

    def reset_indexer(self) -> None:
        """Clear change tracking so the next run reprocesses every blob."""
        self._request("POST", f"/indexers('{quote(self.names['indexer'])}')/reset")

    def index_stats(self) -> dict:
        result = self._request("GET", f"/indexes('{quote(self.names['index'])}')/stats")
        return {
            "index": self.names["index"],
            "chunks": result.get("documentCount"),
            "storage_bytes": result.get("storageSize"),
        }

    def teardown(self, include_knowledge_base: bool = True) -> dict:
        """Delete the search objects in reverse dependency order; blobs are kept."""
        n = self.names
        paths = [
            f"/datasources('{quote(n['data_source'])}')",
            f"/indexes('{quote(n['index'])}')",
            f"/skillsets('{quote(n['skillset'])}')",
            f"/indexers('{quote(n['indexer'])}')",
            f"/knowledgesources('{quote(n['knowledge_source'])}')",
        ]
        if include_knowledge_base:
            paths.append(f"/knowledgebases('{quote(n['knowledge_base'])}')")
        deleted = {}
        for path in reversed(paths):
            result = self._request("DELETE", path, ok=(404,))
            deleted[path] = "not found" if result.get("status_code") == 404 else "deleted"
        return deleted

    def indexer_status(self) -> dict:
        result = self._request("GET", f"/indexers('{quote(self.names['indexer'])}')/status")
        last = result.get("lastResult") or {}
        return {
            "indexer": self.names["indexer"],
            "status": result.get("status"),
            "last_run": last.get("status"),
            "items_processed": last.get("itemsProcessed"),
            "items_failed": last.get("itemsFailed"),
            "errors": [
                str(error.get("errorMessage", ""))[:300] for error in (last.get("errors") or [])
            ][:5],
        }

    def retrieve(self, query: str, limit: int) -> list[dict]:
        """Return the source data of referenced chunks, in reference order."""
        result = self._request(
            "POST",
            f"/knowledgebases('{quote(self.names['knowledge_base'])}')/retrieve",
            {
                "intents": [{"type": "semantic", "search": query}],
                "retrievalReasoningEffort": {"kind": "minimal"},
                "outputMode": "extractiveData",
                "maxOutputDocuments": max(limit, 1),
                "knowledgeSourceParams": [
                    {
                        "knowledgeSourceName": self.names["knowledge_source"],
                        "kind": "searchIndex",
                        "failOnError": True,
                        "includeReferences": True,
                        "includeReferenceSourceData": True,
                        "maxOutputDocuments": MIN_SOURCE_DOCUMENTS,
                    }
                ],
            },
        )
        found = []
        for reference in result.get("references") or []:
            data = reference.get("sourceData") if isinstance(reference, dict) else None
            if isinstance(data, dict):
                found.append({**data, "_doc_key": reference.get("docKey", "")})
            if len(found) >= limit:
                break
        return found


def verified_chunk(data: dict, container_url: str) -> dict | None:
    """Accept a reference only when it is a chunk of a content-addressed blob we index."""
    try:
        search_id = str(data["id"])
        content = str(data["content"])
        url = str(data["url"])
    except (KeyError, TypeError):
        return None
    prefix = f"{container_url.rstrip('/')}/"
    match = _BLOB_PATH.match(url[len(prefix) :]) if url.startswith(prefix) else None
    if not match or not search_id or len(search_id) > 1024 or not content.strip():
        return None
    file_hash, name = match.groups()
    headers = [str(data.get(field) or "").strip() for field in ("header_1", "header_2")]
    return {
        "id": f"document:{file_hash}:s{hashlib.sha256(search_id.encode()).hexdigest()[:12]}",
        "file_hash": file_hash,
        "name": name,
        "search_id": search_id,
        "parent_id": str(data.get("parent_id") or ""),
        "section": " > ".join(header for header in headers if header) or "unsectioned",
        "discipline": str(data.get("discipline") or "unknown"),
        "url": url,
        "retrieved_at": datetime.now(timezone.utc),
        "text": content,
    }
