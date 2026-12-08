import hashlib
from pathlib import Path

import pytest

from workshop_lab.research.documents import DocumentIndex
from workshop_lab.research.models import ResearchError


def _pdf(path: Path, page_texts: list[str]) -> None:
    pypdf = pytest.importorskip("pypdf")
    from pypdf.generic import (
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
    )

    writer = pypdf.PdfWriter()
    for text in page_texts:
        page = writer.add_blank_page(width=612, height=792)
        if text:
            font = DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                }
            )
            page[NameObject("/Resources")] = DictionaryObject(
                {
                    NameObject("/Font"): DictionaryObject(
                        {NameObject("/F1"): writer._add_object(font)}
                    )
                }
            )
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 72 700 Td ({text}) Tj ET".encode("ascii"))
            page[NameObject("/Contents")] = writer._add_object(stream)
    with path.open("wb") as output:
        writer.write(output)


def test_pdf_preserves_original_pages_hash_and_persists(tmp_path):
    document = tmp_path / "public synthetic.pdf"
    _pdf(document, ["", "Synthetic Gulf gas demand is 67000 MMBtu.", "Power market."])
    index = DocumentIndex(tmp_path / "state")
    result = index.ingest(document)
    assert result["pages"] == 3
    assert result["chunks"] == 2
    assert result["file_hash"] == hashlib.sha256(document.read_bytes()).hexdigest()
    evidence = DocumentIndex(tmp_path / "state").search("gas")[0]
    assert evidence.record["page"] == "2"
    assert evidence.record["chunk"] == "1"
    assert evidence.id in result["chunk_ids"]
    assert "#page=2&chunk=1" in evidence.citation
    assert "public_synthetic.pdf" in evidence.citation
    assert str(tmp_path) not in evidence.citation
    assert evidence.observed_at.utcoffset() is not None
    assert evidence.mode == "live"
    assert "local text extraction; lexical index" in evidence.provider
    assert evidence.record["publication_date"] == "unknown"
    assert "not publication time" in evidence.record["observed_at_basis"]
    assert "not fabricated" in evidence.record["content_origin"]
    assert index.ingest(document)["chunk_ids"] == result["chunk_ids"]
    assert len(index.search("gas")) == 1
    assert not (tmp_path / "state" / "position.sqlite").exists()


def test_image_only_empty_corrupt_and_unsupported_rejected(tmp_path):
    index = DocumentIndex(tmp_path / "state")
    blank = tmp_path / "image.pdf"
    _pdf(blank, ["", ""])
    with pytest.raises(ResearchError, match="OCR"):
        index.ingest(blank)
    empty = tmp_path / "empty.txt"
    empty.write_text("")
    with pytest.raises(ResearchError, match="empty"):
        index.ingest(empty)
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    with pytest.raises(ResearchError, match="invalid"):
        index.ingest(bad)
    with pytest.raises(ResearchError, match="supported"):
        index.ingest(tmp_path / "secrets.exe")


def test_lexical_chunks_limits_and_sql_injection(tmp_path):
    index = DocumentIndex(tmp_path / "state")
    document = tmp_path / "research.md"
    document.write_text("Synthetic natural gas storage. " * 200, encoding="utf-8")
    result = index.ingest(document)
    assert result["chunks"] > 1
    assert len(index.search("gas", limit=1)) == 1
    index.search("'; DROP TABLE chunks; --")
    assert index.search("storage")
    assert index.search("the and") == []
    for limit in (0, 21, True, 1.5):
        with pytest.raises(ResearchError, match="limit"):
            index.search("gas", limit)
    with pytest.raises(ResearchError, match="1,000"):
        index.search("x" * 1001)


def test_size_and_chunk_limits_do_not_partially_ingest(tmp_path, monkeypatch):
    from workshop_lab.research import documents

    index = DocumentIndex(tmp_path / "state")
    document = tmp_path / "research.txt"
    document.write_text("gas " * 1000)
    monkeypatch.setattr(documents, "MAX_FILE_BYTES", 10)
    with pytest.raises(ResearchError, match="limit"):
        index.ingest(document)
    monkeypatch.setattr(documents, "MAX_FILE_BYTES", 20000)
    monkeypatch.setattr(documents, "MAX_CHUNKS", 1)
    with pytest.raises(ResearchError, match="chunk"):
        index.ingest(document)
    assert index.search("gas") == []


def test_non_utf8_document_rejected_without_path_leak(tmp_path):
    index = DocumentIndex(tmp_path / "state")
    document = tmp_path / "sensitive-local-name.txt"
    document.write_bytes(b"\xff\xfe")
    with pytest.raises(ResearchError, match="UTF-8") as error:
        index.ingest(document)
    assert str(document) not in str(error.value)


def test_optional_pdf_dependency_and_pdf_page_limit(tmp_path, monkeypatch):
    import sys

    from workshop_lab.research import documents

    index = DocumentIndex(tmp_path / "state")
    document = tmp_path / "public.pdf"
    _pdf(document, ["Synthetic gas research.", "Storage research."])
    monkeypatch.setattr(documents, "MAX_PAGES", 1)
    with pytest.raises(ResearchError, match="page limit"):
        index.ingest(document)
    monkeypatch.setitem(sys.modules, "pypdf", None)
    with pytest.raises(ResearchError, match="optional pypdf"):
        index.ingest(document)
    assert index.search("research") == []
