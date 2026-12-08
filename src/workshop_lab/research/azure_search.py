"""Azure AI Search index plus Foundry IQ knowledge base for research document chunks.

REST api-version 2026-10-01 (GA) for indexes, knowledge sources, knowledge bases and
retrieve. Retrieved content is untrusted data; evidence is only built from references
whose returned source data identifies an indexed chunk.
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from urllib.parse import quote, urlparse

import httpx

from .models import ResearchError

API_VERSION = "2026-10-01"
SEARCH_SCOPE = "https://search.azure.com/.default"
SEMANTIC_CONFIGURATION = "research-semantic"
MIN_SOURCE_DOCUMENTS = 50
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,126}[a-z0-9]$")
FIELDS = (
    "key",
    "evidence_id",
    "file_hash",
    "name",
    "page",
    "chunk",
    "observed_at",
    "extractor",
    "content",
)


def _name(value: str, variable: str) -> str:
    value = value.strip()
    if not _NAME.match(value):
        raise ResearchError(f"{variable} must be lowercase letters, digits and dashes.")
    return value


def search_key(file_hash: str, page: int, chunk: int) -> str:
    # Search keys allow letters, digits, '_', '-' and '='; evidence IDs contain ':'.
    return f"{file_hash}-p{page}-c{chunk}"


class ResearchSearch:
    def __init__(
        self,
        endpoint: str,
        index: str = "research-chunks",
        knowledge_source: str = "research-ks",
        knowledge_base: str = "research-kb",
        api_key: str | None = None,
        token_provider=None,
        transport: httpx.BaseTransport | None = None,
    ):
        parsed = urlparse(endpoint.strip())
        if parsed.scheme != "https" or not (parsed.hostname or "").endswith(".search.windows.net"):
            raise ResearchError(
                "RESEARCH_SEARCH_ENDPOINT must be https://<service>.search.windows.net."
            )
        self.endpoint = f"https://{parsed.hostname}"
        self.index = _name(index, "RESEARCH_SEARCH_INDEX")
        self.knowledge_source = _name(knowledge_source, "RESEARCH_KNOWLEDGE_SOURCE")
        self.knowledge_base = _name(knowledge_base, "RESEARCH_KNOWLEDGE_BASE")
        self._api_key = api_key or None
        self._token_provider = token_provider
        self._transport = transport

    @classmethod
    def from_environment(cls, environ=None, **kwargs) -> ResearchSearch:
        environ = os.environ if environ is None else environ
        endpoint = environ.get("RESEARCH_SEARCH_ENDPOINT", "").strip()
        if not endpoint:
            raise ResearchError("RESEARCH_INDEX=foundry-iq requires RESEARCH_SEARCH_ENDPOINT.")
        return cls(
            endpoint,
            index=environ.get("RESEARCH_SEARCH_INDEX", "") or "research-chunks",
            knowledge_source=environ.get("RESEARCH_KNOWLEDGE_SOURCE", "") or "research-ks",
            knowledge_base=environ.get("RESEARCH_KNOWLEDGE_BASE", "") or "research-kb",
            api_key=environ.get("AZURE_SEARCH_API_KEY", "").strip() or None,
            **kwargs,
        )

    @property
    def auth(self) -> str:
        return "api-key" if self._api_key else "entra"

    def _headers(self) -> dict:
        if self._api_key:
            return {"api-key": self._api_key}
        if self._token_provider is None:
            try:
                from azure.identity import DefaultAzureCredential
            except ImportError:
                raise ResearchError(
                    "Set AZURE_SEARCH_API_KEY or install azure-identity for Entra sign-in."
                ) from None
            credential = DefaultAzureCredential()
            self._token_provider = lambda: credential.get_token(SEARCH_SCOPE).token
        try:
            token = self._token_provider()
        except Exception as error:
            raise ResearchError(
                f"Azure AI Search sign-in failed ({type(error).__name__}); no fallback."
            ) from None
        return {"Authorization": f"Bearer {token}"}

    def _request(self, method: str, path: str, body: dict) -> dict:
        try:
            with httpx.Client(
                base_url=self.endpoint,
                transport=self._transport,
                timeout=60,
                follow_redirects=False,
            ) as client:
                response = client.request(
                    method,
                    path,
                    params={"api-version": API_VERSION},
                    json=body,
                    headers=self._headers(),
                )
        except httpx.HTTPError as error:
            raise ResearchError(
                f"Azure AI Search request failed ({type(error).__name__}); no fallback."
            ) from None
        if response.status_code >= 300:
            raise ResearchError(
                f"Azure AI Search returned HTTP {response.status_code} for {path.split('(')[0]}."
            )
        return response.json() if response.content else {}

    def setup(self) -> dict:
        string = {"type": "Edm.String", "filterable": True, "retrievable": True}
        self._request(
            "PUT",
            f"/indexes('{quote(self.index)}')",
            {
                "name": self.index,
                "fields": [
                    {**string, "name": "key", "key": True},
                    {**string, "name": "evidence_id"},
                    {**string, "name": "file_hash"},
                    {**string, "name": "name", "searchable": True},
                    {"name": "page", "type": "Edm.Int32", "filterable": True},
                    {"name": "chunk", "type": "Edm.Int32", "filterable": True},
                    {"name": "observed_at", "type": "Edm.DateTimeOffset", "filterable": True},
                    {**string, "name": "extractor"},
                    {"name": "content", "type": "Edm.String", "searchable": True},
                ],
                "semantic": {
                    "defaultConfiguration": SEMANTIC_CONFIGURATION,
                    "configurations": [
                        {
                            "name": SEMANTIC_CONFIGURATION,
                            "prioritizedFields": {
                                "titleField": {"fieldName": "name"},
                                "prioritizedContentFields": [{"fieldName": "content"}],
                            },
                        }
                    ],
                },
            },
        )
        self._request(
            "PUT",
            f"/knowledgesources/{quote(self.knowledge_source)}",
            {
                "name": self.knowledge_source,
                "kind": "searchIndex",
                "searchIndexParameters": {
                    "searchIndexName": self.index,
                    "semanticConfigurationName": SEMANTIC_CONFIGURATION,
                    "sourceDataFields": [{"name": field} for field in FIELDS],
                },
            },
        )
        self._request(
            "PUT",
            f"/knowledgebases('{quote(self.knowledge_base)}')",
            {
                "name": self.knowledge_base,
                "knowledgeSources": [{"name": self.knowledge_source}],
                "retrievalReasoningEffort": {"kind": "minimal"},
                "outputMode": "extractiveData",
            },
        )
        return {
            "index": self.index,
            "knowledge_source": self.knowledge_source,
            "knowledge_base": self.knowledge_base,
            "api_version": API_VERSION,
            "auth": self.auth,
        }

    def upload(self, chunks: list[dict]) -> int:
        for start in range(0, len(chunks), 500):
            batch = chunks[start : start + 500]
            self._request(
                "POST",
                f"/indexes('{quote(self.index)}')/docs/index",
                {"value": [{"@search.action": "mergeOrUpload", **chunk} for chunk in batch]},
            )
        return len(chunks)

    def retrieve(self, query: str, limit: int) -> list[dict]:
        """Return the source data of referenced chunks, in reference order."""
        result = self._request(
            "POST",
            f"/knowledgebases('{quote(self.knowledge_base)}')/retrieve",
            {
                "intents": [{"type": "semantic", "search": query}],
                "retrievalReasoningEffort": {"kind": "minimal"},
                "outputMode": "extractiveData",
                "maxOutputDocuments": max(limit, 1),
                "knowledgeSourceParams": [
                    {
                        "knowledgeSourceName": self.knowledge_source,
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


def verified_chunk(data: dict) -> dict | None:
    """Accept returned source data only when it consistently identifies a chunk."""
    try:
        file_hash = str(data["file_hash"])
        page, chunk = int(data["page"]), int(data["chunk"])
        observed_at = datetime.fromisoformat(str(data["observed_at"]).replace("Z", "+00:00"))
        content = str(data["content"])
    except (KeyError, TypeError, ValueError):
        return None
    if not re.fullmatch(r"[0-9a-f]{64}", file_hash) or observed_at.tzinfo is None:
        return None
    expected = f"document:{file_hash}:p{page}:c{chunk}"
    if data.get("evidence_id") != expected or data.get("key") != search_key(file_hash, page, chunk):
        return None
    return {
        "id": expected,
        "file_hash": file_hash,
        "name": str(data.get("name") or "document"),
        "page": page,
        "chunk": chunk,
        "observed_at": observed_at,
        "extractor": str(data.get("extractor") or "unknown"),
        "text": content,
    }
