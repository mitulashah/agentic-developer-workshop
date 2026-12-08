"""Size-limited, persistent lexical retrieval of locally supplied research documents."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .models import Evidence, ResearchError

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_PAGES = 500
MAX_CHUNKS = 2000
CHUNK_CHARACTERS = 1800
MAX_RESULTS = 20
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


class DocumentIndex:
    """SQLite lexical index; no embeddings, OCR, or external document uploads."""

    def __init__(self, state_dir: Path):
        state_dir = Path(state_dir)
        state_dir.mkdir(parents=True, exist_ok=True)
        self.path = state_dir / "documents.sqlite"
        with self._connect() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS chunks (
                id TEXT PRIMARY KEY, file_hash TEXT NOT NULL, name TEXT NOT NULL,
                page INTEGER NOT NULL, chunk INTEGER NOT NULL,
                observed_at TEXT NOT NULL, text TEXT NOT NULL)"""
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def ingest(self, path: Path) -> dict:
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
        pages = self._pages(data, path.suffix.lower())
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
                    )
                )
                if len(rows) > MAX_CHUNKS:
                    raise ResearchError("Document exceeds the 2,000 chunk limit.")
        if not rows:
            raise ResearchError(
                "Document has no extractable text; image-only PDFs require future OCR."
            )
        with self._connect() as connection:
            # Content-addressing makes repeated ingestion idempotent.
            connection.executemany(
                "INSERT OR IGNORE INTO chunks VALUES (?, ?, ?, ?, ?, ?, ?)", rows
            )
        return {
            "file_hash": file_hash,
            "name": name,
            "pages": len(pages),
            "chunks": len(rows),
            "chunk_ids": [row[0] for row in rows],
            "retrieval": "lexical",
        }

    @staticmethod
    def _pages(data: bytes, suffix: str) -> list[str]:
        if suffix != ".pdf":
            try:
                return [data.decode("utf-8")]
            except UnicodeDecodeError:
                raise ResearchError("Text documents must use UTF-8.") from None
        try:
            from io import BytesIO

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
        if not terms:
            return []
        # Fixed SQL and bound LIKE patterns: document text cannot become SQL.
        predicates = " OR ".join("lower(text) LIKE ? ESCAPE '\\'" for _ in terms)
        scores = " + ".join(
            "CASE WHEN lower(text) LIKE ? ESCAPE '\\' THEN 1 ELSE 0 END" for _ in terms
        )
        patterns = [f"%{term}%" for term in terms]
        with self._connect() as connection:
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
                provider="local uploaded document (lexical extraction)",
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
                    "content_origin": "actual local document extraction, not fabricated content",
                    "publication_date": "unknown",
                    "observed_at_basis": "local extraction/indexing time, not publication time",
                    "freshness": "document publication and currentness are not verified",
                },
            )
            for row in rows
        ]
