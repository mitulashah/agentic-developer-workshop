from __future__ import annotations

import hashlib
import io
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from .models import Clause, ContractError, ExtractedDocument, Side

MAX_BYTES = 20 * 1024 * 1024
EXTRACTORS = ("local", "document-intelligence", "content-understanding")
LOCAL_SUFFIXES = {".md", ".txt", ".pdf"}
SKIP_ROLES = {"pageHeader", "pageFooter", "pageNumber", "footnote"}
_PAGE_MARKER = re.compile(r"^\s*<!--\s*page\s+(\d+)\s*-->\s*$", re.IGNORECASE)
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_NUMBERED = re.compile(
    r"^(?:(?i:section|article)\s+)?(\d+(?:\.\d+)*)[.)]?\s+"
    r"([A-Z][A-Za-z0-9 ,&/'()\-]{0,60}[A-Za-z)])$"
)


@dataclass(frozen=True)
class Block:
    """One extracted paragraph or line with its layout role and page."""

    text: str
    page: int | None
    role: str | None = None


class Extractor(Protocol):
    name: str

    def extract(self, data: bytes, filename: str, side: Side) -> ExtractedDocument: ...


def _split_heading(text: str) -> tuple[str | None, str]:
    match = _NUMBERED.match(text.strip())
    if match:
        return match.group(1), match.group(2).strip()
    return None, text.strip()


def build_clauses(blocks: Iterable[Block], side: Side) -> list[Clause]:
    """Group blocks into clauses, starting a new clause at each section heading."""

    clauses: list[Clause] = []
    heading: tuple[str | None, str, int | None] | None = None
    body: list[str] = []

    def flush() -> None:
        if heading is not None:
            number, title, page = heading
            clauses.append(
                Clause(
                    id=f"{side}{len(clauses) + 1}",
                    side=side,
                    number=number,
                    heading=title,
                    text=" ".join(" ".join(body).split()),
                    page=page,
                )
            )

    for block in blocks:
        text = block.text.strip()
        if not text or block.role in SKIP_ROLES or block.role == "title":
            continue
        is_heading = block.role == "sectionHeading" or (
            block.role is None and _NUMBERED.match(text) is not None and len(text) <= 90
        )
        if is_heading:
            flush()
            number, title = _split_heading(text.lstrip("#").strip())
            heading = (number, title, block.page)
            body = []
        elif heading is not None:
            body.append(text)
    flush()
    return clauses


def markdown_blocks(text: str) -> list[Block]:
    blocks: list[Block] = []
    page: int | None = 1
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            blocks.append(Block(" ".join(paragraph), page))
            paragraph.clear()

    for line in text.splitlines():
        marker = _PAGE_MARKER.match(line)
        heading = _MD_HEADING.match(line)
        if marker:
            flush()
            page = int(marker.group(1))
        elif heading:
            flush()
            role = "title" if len(heading.group(1)) == 1 else "sectionHeading"
            blocks.append(Block(heading.group(2), page, role))
        elif not line.strip():
            flush()
        else:
            paragraph.append(line.strip())
    flush()
    return blocks


def text_blocks(pages: Iterable[tuple[int, str]]) -> list[Block]:
    return [Block(line, number) for number, content in pages for line in content.splitlines()]


def _document(
    side: Side, filename: str, data: bytes, provider: str, clauses: list[Clause], pages: int | None
) -> ExtractedDocument:
    if not clauses:
        raise ContractError(
            f"No numbered sections found in {filename}. Use a document with section headings."
        )
    return ExtractedDocument(
        side=side,
        name=filename,
        sha256=hashlib.sha256(data).hexdigest(),
        provider=provider,
        extracted_at=datetime.now(UTC),
        page_count=pages,
        clauses=clauses,
    )


def _check_size(data: bytes, filename: str) -> None:
    if not data:
        raise ContractError(f"{filename} is empty.")
    if len(data) > MAX_BYTES:
        raise ContractError(f"{filename} is larger than {MAX_BYTES // (1024 * 1024)} MB.")


class LocalExtractor:
    name = "local"

    def extract(self, data: bytes, filename: str, side: Side) -> ExtractedDocument:
        _check_size(data, filename)
        suffix = Path(filename).suffix.lower()
        if suffix not in LOCAL_SUFFIXES:
            raise ContractError(
                f"Local extraction supports {', '.join(sorted(LOCAL_SUFFIXES))}. "
                "Use an Azure extractor for other formats."
            )
        if suffix == ".pdf":
            try:
                from pypdf import PdfReader
            except ImportError as error:
                raise ContractError(
                    'PDF extraction needs pypdf: pip install -c requirements.lock -e ".[contracts]"'
                ) from error
            reader = PdfReader(io.BytesIO(data))
            pages = [
                (index + 1, page.extract_text() or "") for index, page in enumerate(reader.pages)
            ]
            if not any(content.strip() for _, content in pages):
                raise ContractError(
                    f"{filename} has no extractable text. Use an Azure extractor for scanned files."
                )
            clauses = build_clauses(text_blocks(pages), side)
            return _document(side, filename, data, self.name, clauses, len(pages))
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ContractError(f"{filename} is not UTF-8 text.") from error
        blocks = (
            markdown_blocks(text)
            if suffix == ".md"
            else text_blocks((index + 1, page) for index, page in enumerate(text.split("\f")))
        )
        pages = max((block.page or 1 for block in blocks), default=1)
        return _document(side, filename, data, self.name, build_clauses(blocks, side), pages)


def _credential(key_variable: str):
    key = os.getenv(key_variable)
    if key:
        from azure.core.credentials import AzureKeyCredential

        return AzureKeyCredential(key)
    try:
        from azure.identity import DefaultAzureCredential
    except ImportError as error:
        raise ContractError(
            f"Set {key_variable} or install azure-identity: "
            f'pip install -c requirements.lock -e ".[contracts]"'
        ) from error
    return DefaultAzureCredential()


def _required(variable: str) -> str:
    value = os.getenv(variable, "").strip()
    if not value:
        raise ContractError(f"Set {variable} to use this extractor.")
    return value


def _service_error(provider: str, error: Exception) -> ContractError:
    status = getattr(error, "status_code", None)
    suffix = f" (HTTP {status})" if status else ""
    return ContractError(f"{provider} extraction failed: {type(error).__name__}{suffix}.")


class DocumentIntelligenceExtractor:
    """Azure AI Document Intelligence layout model; paragraphs keep roles and pages."""

    name = "document-intelligence"

    def __init__(self, client=None, model: str | None = None) -> None:
        self._client = client
        self.model = model or os.getenv("CONTRACTS_DI_MODEL", "prebuilt-layout")

    def _get_client(self):
        if self._client is None:
            endpoint = _required("DOCUMENTINTELLIGENCE_ENDPOINT")
            try:
                from azure.ai.documentintelligence import DocumentIntelligenceClient
            except ImportError as error:
                raise ContractError(
                    "Install the contracts extra: "
                    'pip install -c requirements.lock -e ".[contracts]"'
                ) from error
            self._client = DocumentIntelligenceClient(
                endpoint=endpoint,
                credential=_credential("DOCUMENTINTELLIGENCE_KEY"),
            )
        return self._client

    def extract(self, data: bytes, filename: str, side: Side) -> ExtractedDocument:
        _check_size(data, filename)
        client = self._get_client()
        try:
            poller = client.begin_analyze_document(
                self.model,
                io.BytesIO(data),
                content_type="application/octet-stream",
            )
            result = poller.result()
        except ContractError:
            raise
        except Exception as error:
            raise _service_error("Document Intelligence", error) from error
        blocks = [
            Block(
                paragraph.content or "",
                paragraph.bounding_regions[0].page_number if paragraph.bounding_regions else None,
                paragraph.role,
            )
            for paragraph in result.paragraphs or []
        ]
        pages = len(result.pages or []) or None
        return _document(side, filename, data, self.name, build_clauses(blocks, side), pages)


_SOURCE_PAGE = re.compile(r"D\((\d+),")


class ContentUnderstandingExtractor:
    """Azure Content Understanding analyzer (GA API); defaults to prebuilt-layout."""

    name = "content-understanding"

    def __init__(self, client=None, analyzer: str | None = None) -> None:
        self._client = client
        self.analyzer = analyzer or os.getenv("CONTRACTS_CU_ANALYZER", "prebuilt-layout")

    def _get_client(self):
        if self._client is None:
            endpoint = _required("CONTENTUNDERSTANDING_ENDPOINT")
            try:
                from azure.ai.contentunderstanding import ContentUnderstandingClient
            except ImportError as error:
                raise ContractError(
                    "Install the contracts extra: "
                    'pip install -c requirements.lock -e ".[contracts]"'
                ) from error
            self._client = ContentUnderstandingClient(
                endpoint=endpoint,
                credential=_credential("CONTENTUNDERSTANDING_KEY"),
            )
        return self._client

    @staticmethod
    def _page(paragraph, pages) -> int | None:
        span = getattr(paragraph, "span", None)
        if span is not None:
            for page in pages or []:
                for page_span in page.spans or []:
                    if page_span.offset <= span.offset < page_span.offset + page_span.length:
                        return page.page_number
        match = _SOURCE_PAGE.match(getattr(paragraph, "source", None) or "")
        return int(match.group(1)) if match else None

    def extract(self, data: bytes, filename: str, side: Side) -> ExtractedDocument:
        _check_size(data, filename)
        client = self._get_client()
        try:
            result = client.begin_analyze_binary(
                analyzer_id=self.analyzer, binary_input=data
            ).result()
        except ContractError:
            raise
        except Exception as error:
            raise _service_error("Content Understanding", error) from error
        if not result.contents:
            raise ContractError(f"Content Understanding returned no content for {filename}.")
        content = result.contents[0]
        paragraphs = getattr(content, "paragraphs", None) or []
        pages = getattr(content, "pages", None) or []
        if paragraphs:
            blocks = [
                Block(paragraph.content or "", self._page(paragraph, pages), paragraph.role)
                for paragraph in paragraphs
            ]
        else:
            blocks = markdown_blocks(content.markdown or "")
        page_count = len(pages) or None
        return _document(side, filename, data, self.name, build_clauses(blocks, side), page_count)


def get_extractor(name: str | None = None) -> Extractor:
    selected = (name or os.getenv("CONTRACTS_EXTRACTOR", "local")).strip().lower()
    if selected == "local":
        return LocalExtractor()
    if selected == "document-intelligence":
        return DocumentIntelligenceExtractor()
    if selected == "content-understanding":
        return ContentUnderstandingExtractor()
    raise ContractError(f"Unknown extractor {selected!r}. Choose one of: {', '.join(EXTRACTORS)}.")


def extract_file(path: Path, side: Side, extractor: Extractor | None = None) -> ExtractedDocument:
    if not path.is_file():
        raise ContractError(f"File not found: {path}")
    return (extractor or get_extractor()).extract(path.read_bytes(), path.name, side)
