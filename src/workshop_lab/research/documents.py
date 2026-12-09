"""Size-limited, persistent lexical retrieval of locally supplied research documents."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from .models import Evidence, ResearchError

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_PAGES = 500
MAX_CHUNKS = 2000
CHUNK_CHARACTERS = 1800
MAX_RESULTS = 20
EXTRACTORS = ("local", "document-intelligence", "content-understanding")
INDEXES = ("local", "foundry-iq")
_EXTRACTOR_LABELS = {
    "local": "local text extraction",
    "document-intelligence": "Document Intelligence layout",
    "content-understanding": "Content Understanding layout",
}
_STOPWORDS = frozenset(
    "a an and are as at be by for from how in is it of on or s the to what with".split()
)


def search_terms(query: str) -> list[str]:
    if not isinstance(query, str) or len(query) > 1000:
        raise ResearchError("Search query must be text of at most 1,000 characters.")
    return list(
        dict.fromkeys(
            word for word in re.findall(r"[a-z0-9]+", query.lower()) if word not in _STOPWORDS
        )
    )[:12]


def validated_limit(limit: int) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
        raise ResearchError("Search limit must be an integer between 1 and 20.")
    return limit


def _safe_name(path: Path) -> str:
    # Store a display name, never the uploader's full filesystem path.
    return re.sub(r"[^A-Za-z0-9._-]", "_", path.name)[:120] or "document"


def document_settings(environ=None) -> tuple[str, str]:
    environ = os.environ if environ is None else environ
    extractor = environ.get("RESEARCH_PDF_EXTRACTOR", "local").strip().lower() or "local"
    index = environ.get("RESEARCH_INDEX", "local").strip().lower() or "local"
    if extractor not in EXTRACTORS:
        raise ResearchError(f"RESEARCH_PDF_EXTRACTOR must be one of {', '.join(EXTRACTORS)}.")
    if index not in INDEXES:
        raise ResearchError(f"RESEARCH_INDEX must be one of {', '.join(INDEXES)}.")
    return extractor, index


def provider_label(extractor: str, index: str) -> str:
    if index == "foundry-iq":
        # The search indexer's skillset extracts PDFs; RESEARCH_PDF_EXTRACTOR is local-only.
        return (
            "uploaded documents (Document Intelligence layout skill in Azure AI Search; "
            "Foundry IQ knowledge base)"
        )
    return f"uploaded documents ({_EXTRACTOR_LABELS[extractor]}; lexical index)"


def azure_pages(data: bytes, extractor: str, client=None) -> list[str]:
    """Group layout paragraphs by page, skipping headers, footers and page numbers."""
    from ..contracts.extraction import (
        SKIP_ROLES,
        ContentUnderstandingExtractor,
        DocumentIntelligenceExtractor,
        markdown_blocks,
    )
    from ..contracts.models import ContractError

    try:
        if extractor == "document-intelligence":
            service = DocumentIntelligenceExtractor(client=client, model="prebuilt-layout")
            result = (
                service._get_client()
                .begin_analyze_document(
                    service.model, BytesIO(data), content_type="application/octet-stream"
                )
                .result()
            )
            blocks = [
                (
                    paragraph.bounding_regions[0].page_number
                    if paragraph.bounding_regions
                    else None,
                    paragraph.role,
                    paragraph.content or "",
                )
                for paragraph in result.paragraphs or []
            ]
        else:
            service = ContentUnderstandingExtractor(client=client, analyzer="prebuilt-layout")
            result = (
                service._get_client()
                .begin_analyze_binary(analyzer_id=service.analyzer, binary_input=data)
                .result()
            )
            content = (result.contents or [None])[0]
            if content is None:
                raise ResearchError("Content Understanding returned no content.")
            paragraphs = getattr(content, "paragraphs", None) or []
            pages = getattr(content, "pages", None) or []
            blocks = (
                [
                    (service._page(paragraph, pages), paragraph.role, paragraph.content or "")
                    for paragraph in paragraphs
                ]
                if paragraphs
                else [
                    (block.page, block.role, block.text)
                    for block in markdown_blocks(content.markdown or "")
                ]
            )
    except ResearchError:
        raise
    except ContractError as error:
        raise ResearchError(str(error)) from None
    except Exception as error:
        status = getattr(error, "status_code", None)
        suffix = f" (HTTP {status})" if status else ""
        raise ResearchError(
            f"{_EXTRACTOR_LABELS[extractor]} extraction failed: "
            f"{type(error).__name__}{suffix}; no local fallback."
        ) from None
    by_page: dict[int, list[str]] = {}
    for page, role, text in blocks:
        # Text without a page cannot be cited to a page, so it is not indexed.
        if page and role not in SKIP_ROLES and text.strip():
            by_page.setdefault(int(page), []).append(text.strip())
    if not by_page:
        return []
    if max(by_page) > MAX_PAGES:
        raise ResearchError("PDF exceeds the 500 page limit.")
    return ["\n".join(by_page.get(number, [])) for number in range(1, max(by_page) + 1)]


class DocumentIndex:
    """SQLite lexical index, or a Foundry IQ knowledge base over the custom search index."""

    def __init__(self, state_dir: Path, environ=None, *, layout_client=None, search=None):
        self._environ = os.environ if environ is None else environ
        self._layout_client = layout_client
        self._search = search
        state_dir = Path(state_dir)
        state_dir.mkdir(parents=True, exist_ok=True)
        self.path = state_dir / "documents.sqlite"
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS chunks (
                id TEXT PRIMARY KEY, file_hash TEXT NOT NULL, name TEXT NOT NULL,
                page INTEGER NOT NULL, chunk INTEGER NOT NULL,
                observed_at TEXT NOT NULL, text TEXT NOT NULL)"""
            )
            columns = {row[1] for row in connection.execute("PRAGMA table_info(chunks)")}
            if "extractor" not in columns:
                connection.execute(
                    "ALTER TABLE chunks ADD COLUMN extractor TEXT NOT NULL DEFAULT 'local'"
                )

    def settings(self) -> tuple[str, str]:
        return document_settings(self._environ)

    def _remote(self):
        if self._search is None:
            from .azure_search import ResearchSearch

            self._search = ResearchSearch.from_environment(self._environ)
        return self._search

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def ingest(self, path: Path) -> dict:
        extractor, index = self.settings()
        path = Path(path)
        if path.suffix.lower() not in {".pdf", ".txt", ".md"}:
            raise ResearchError("Only PDF, TXT, and Markdown documents are supported.")
        try:
            if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
                raise ResearchError("Document is missing or exceeds the 20 MiB limit.")
            with path.open("rb") as stream:
                data = stream.read(MAX_FILE_BYTES + 1)
            if len(data) > MAX_FILE_BYTES:
                raise ResearchError("Document exceeds the 20 MiB limit.")
        except OSError:
            raise ResearchError("Document cannot be read.") from None
        if not data:
            raise ResearchError("Document is empty.")
        file_hash = hashlib.sha256(data).hexdigest()
        name = _safe_name(path)
        suffix = path.suffix.lower()
        if index == "foundry-iq":
            return self._index_remotely(data, name, file_hash, suffix)
        # Layout services are used for PDFs; TXT and Markdown are decoded locally.
        used = extractor if suffix == ".pdf" else "local"
        pages = (
            self._pages(data, suffix)
            if used == "local"
            else azure_pages(data, used, self._layout_client)
        )
        now = datetime.now(timezone.utc).isoformat()
        rows = []
        for page_number, text in enumerate(pages, 1):
            text = text.replace("\x00", "").strip()
            for offset in range(0, len(text), CHUNK_CHARACTERS):
                chunk = offset // CHUNK_CHARACTERS + 1
                rows.append(
                    (
                        f"document:{file_hash}:p{page_number}:c{chunk}",
                        file_hash,
                        name,
                        page_number,
                        chunk,
                        now,
                        text[offset : offset + CHUNK_CHARACTERS],
                        used,
                    )
                )
                if len(rows) > MAX_CHUNKS:
                    raise ResearchError("Document exceeds the 2,000 chunk limit.")
        if not rows:
            raise ResearchError(
                "Document has no extractable text; image-only PDFs require future OCR."
            )
        with closing(self._connect()) as connection, connection:
            # Content-addressing makes repeated ingestion idempotent.
            connection.executemany(
                "INSERT OR IGNORE INTO chunks "
                "(id, file_hash, name, page, chunk, observed_at, text, extractor) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        return {
            "file_hash": file_hash,
            "name": name,
            "pages": len(pages),
            "chunks": len(rows),
            "chunk_ids": [row[0] for row in rows],
            "extractor": used,
            "index": index,
            "retrieval": "lexical",
        }

    def _index_remotely(self, data: bytes, name: str, file_hash: str, suffix: str) -> dict:
        # The search indexer extracts, chunks and embeds; nothing is stored locally.
        if suffix != ".pdf":
            raise ResearchError(
                "RESEARCH_INDEX=foundry-iq indexes PDFs; the search skillset extracts them."
            )
        receipt = self._remote().upload_document(data, name, file_hash)
        return {
            "file_hash": file_hash,
            "name": name,
            "pages": None,
            "chunks": None,
            "chunk_ids": [],
            "extractor": "document-layout-skill",
            "index": "foundry-iq",
            "retrieval": "foundry-iq",
            **receipt,
        }

    @staticmethod
    def _pages(data: bytes, suffix: str) -> list[str]:
        if suffix != ".pdf":
            try:
                return [data.decode("utf-8")]
            except UnicodeDecodeError:
                raise ResearchError("Text documents must use UTF-8.") from None
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ResearchError("PDF ingestion requires the optional pypdf package.") from None
        try:
            reader = PdfReader(BytesIO(data))
            if reader.is_encrypted:
                raise ResearchError("Encrypted PDFs are not supported.")
            if len(reader.pages) > MAX_PAGES:
                raise ResearchError("PDF exceeds the 500 page limit.")
            pages = []
            total_characters = 0
            for page in reader.pages:
                text = page.extract_text() or ""
                total_characters += len(text)
                if total_characters > MAX_CHUNKS * CHUNK_CHARACTERS:
                    raise ResearchError("PDF exceeds the extracted text limit.")
                pages.append(text)
            return pages
        except ResearchError:
            raise
        except Exception:
            raise ResearchError("PDF is invalid or its text cannot be extracted.") from None

    def search(self, query: str, limit: int = 5) -> list[Evidence]:
        terms = search_terms(query)
        validated_limit(limit)
        extractor, index = self.settings()
        if index == "foundry-iq":
            return self._knowledge_base_search(query, limit, extractor)
        if not terms:
            return []
        # Fixed SQL and bound LIKE patterns: document text cannot become SQL.
        predicates = " OR ".join("lower(text) LIKE ? ESCAPE '\\'" for _ in terms)
        scores = " + ".join(
            "CASE WHEN lower(text) LIKE ? ESCAPE '\\' THEN 1 ELSE 0 END" for _ in terms
        )
        patterns = [f"%{term}%" for term in terms]
        with closing(self._connect()) as connection, connection:
            connection.execute("PRAGMA query_only = ON")
            rows = connection.execute(
                f"SELECT *, ({scores}) AS score FROM chunks WHERE {predicates} "
                "ORDER BY score DESC, id LIMIT ?",
                [*patterns, *patterns, limit],
            ).fetchall()
        return [
            Evidence(
                id=row["id"],
                source="research",
                provider=provider_label(row["extractor"], index),
                mode="live",
                observed_at=datetime.fromisoformat(row["observed_at"]),
                citation=(
                    f"document://{row['file_hash']}/{row['name']}"
                    f"#page={row['page']}&chunk={row['chunk']}"
                ),
                text=row["text"],
                record={
                    "file_hash": row["file_hash"],
                    "name": row["name"],
                    "page": str(row["page"]),
                    "chunk": str(row["chunk"]),
                    "content_origin": "actual document extraction, not fabricated content",
                    "extractor": row["extractor"],
                    "retrieved_via": "local lexical index",
                    "publication_date": "unknown",
                    "observed_at_basis": "local extraction/indexing time, not publication time",
                    "freshness": "document publication and currentness are not verified",
                },
            )
            for row in rows
        ]

    def _knowledge_base_search(self, query: str, limit: int, extractor: str) -> list[Evidence]:
        from urllib.parse import quote

        from .azure_search import verified_chunk

        if not query.strip():
            return []
        remote = self._remote()
        container_url = remote.pipeline.container_url()
        evidence = []
        for data in remote.retrieve(query, limit):
            chunk = verified_chunk(data, container_url)
            if chunk is None or any(item.id == chunk["id"] for item in evidence):
                continue
            evidence.append(
                Evidence(
                    id=chunk["id"],
                    source="research",
                    provider=provider_label(extractor, "foundry-iq"),
                    mode="live",
                    observed_at=chunk["retrieved_at"],
                    citation=(
                        f"document://{chunk['file_hash']}/{chunk['name']}"
                        f"#section={quote(chunk['section'])}&chunk={chunk['id'].rsplit(':', 1)[1]}"
                    ),
                    text=chunk["text"],
                    record={
                        "file_hash": chunk["file_hash"],
                        "name": chunk["name"],
                        "section": chunk["section"],
                        "page": "not available (Document Layout markdown sections)",
                        "discipline": chunk["discipline"],
                        "blob_url": chunk["url"],
                        "search_doc_key": chunk["search_id"],
                        "parent_id": chunk["parent_id"],
                        "content_origin": "Document Intelligence layout skill extraction",
                        "extractor": "document-layout-skill",
                        "retrieved_via": "Foundry IQ knowledge base (Azure AI Search)",
                        "publication_date": "unknown",
                        "observed_at_basis": (
                            "retrieval time; the index stores no extraction or publication time"
                        ),
                        "freshness": "document publication and currentness are not verified",
                    },
                )
            )
        return evidence
