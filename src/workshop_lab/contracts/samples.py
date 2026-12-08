from __future__ import annotations

import textwrap
from pathlib import Path

from .extraction import markdown_blocks

_LINE_WIDTH = 88
_LINES_PER_PAGE = 54


def _escape(text: str) -> str:
    text = text.encode("latin-1", "replace").decode("latin-1")
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _page_stream(lines: list[str]) -> bytes:
    commands = ["BT", "/F1 10 Tf", "13 TL", "54 750 Td"]
    for line in lines:
        commands.append(f"({_escape(line)}) Tj T*")
    commands.append("ET")
    return "\n".join(commands).encode("latin-1")


def text_pdf(pages: list[list[str]]) -> bytes:
    """Write a minimal text PDF with one Helvetica text block per page."""

    objects: list[bytes] = []
    page_ids = [4 + index * 2 for index in range(len(pages))]
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for index, lines in enumerate(pages):
        stream = _page_stream(lines)
        objects.append(
            (
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page_ids[index] + 1} 0 R >>"
            ).encode()
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream")
    output = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(output)
    output += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        output += f"{offset:010d} 00000 n \n".encode()
    output += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(output)


def markdown_to_pdf(text: str) -> bytes:
    """Render a sample contract to PDF, keeping its page breaks and section headings."""

    pages: dict[int, list[str]] = {}
    for block in markdown_blocks(text):
        lines = pages.setdefault(block.page or 1, [])
        if block.role in {"title", "sectionHeading"}:
            if lines:
                lines.append("")
            lines.append(block.text)
        else:
            lines.extend(textwrap.wrap(block.text, _LINE_WIDTH))
    rendered: list[list[str]] = []
    for number in sorted(pages):
        lines = pages[number]
        for start in range(0, len(lines), _LINES_PER_PAGE):
            rendered.append(lines[start : start + _LINES_PER_PAGE])
    return text_pdf(rendered or [[""]])


def write_sample_pdfs(source: Path, out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for path in sorted(source.glob("*.md")):
        target = out / f"{path.stem}.pdf"
        target.write_bytes(markdown_to_pdf(path.read_text(encoding="utf-8")))
        written.append(target)
    return written
