from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from difflib import SequenceMatcher

from .models import Citation, Clause, ComparisonReport, ExtractedDocument, Finding, Status

# (key, label, heading patterns) in priority order; first match wins.
TERMS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("parties", "Parties", (r"\bpart(y|ies)\b",)),
    ("governing_law", "Governing law", (r"governing law", r"applicable law", r"jurisdiction")),
    ("force_majeure", "Force majeure", (r"force majeure",)),
    ("limitation_of_liability", "Limitation of liability", (r"liabilit",)),
    ("termination", "Termination", (r"terminat",)),
    ("term", "Contract term", (r"\bterm\b", r"duration", r"effective date")),
    ("quantity", "Contract quantity", (r"quantit", r"volume")),
    ("delivery_point", "Delivery point", (r"delivery point", r"point of delivery", r"delivery")),
    ("price", "Contract price", (r"\bpric", r"consideration")),
    ("payment", "Payment terms", (r"payment", r"invoic", r"billing")),
    ("credit_support", "Credit support", (r"credit", r"collateral", r"security")),
    ("confidentiality", "Confidentiality", (r"confidential",)),
    ("assignment", "Assignment", (r"assign",)),
    ("notices", "Notices", (r"\bnotices?\b",)),
    ("indemnity", "Indemnification", (r"indemn",)),
)
_LABELS = {key: label for key, label, _ in TERMS}

_NUMBER_WORDS = re.compile(r"\b[a-z]+(?:-[a-z]+)?\s+\((\d+)\)")
_VALUE_PATTERNS = (
    re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:million|billion))?", re.IGNORECASE),
    re.compile(r"\b\d[\d,]*(?:\.\d+)?\s?%"),
    re.compile(
        r"\b\d[\d,]*(?:\.\d+)?\s+(?:business\s+|calendar\s+)?(?:days?|months?|years?|hours?)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b\d[\d,]*(?:\.\d+)?\s?(?:MMBtu|Dth|MWh|MW|bbl|barrels|gallons)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:January|February|March|April|May|June|July|August|September|October|November|"
        r"December)\s+\d{1,2},\s+\d{4}\b"
    ),
    re.compile(r"\bState of [A-Z][a-z]+(?: [A-Z][a-z]+)?\b"),
    re.compile(r"\b(?:England and Wales|Henry Hub|Houston Ship Channel|Katy Hub)\b"),
)
_POLARITY = re.compile(r"\b(?:not|no|never|neither|nor|without|except|unless|only)\b")
_SIMILAR = 0.9
QUOTE_LIMIT = 500
SAME_TEXT = "Same text."


def term_for(heading: str) -> str:
    lowered = heading.lower()
    for key, _, patterns in TERMS:
        if any(re.search(pattern, lowered) for pattern in patterns):
            return key
    slug = re.sub(r"[^a-z0-9]+", "_", lowered).strip("_")
    return f"other:{slug or 'untitled'}"


def label_for(term: str, clauses: list[Clause]) -> str:
    if term in _LABELS:
        return _LABELS[term]
    return clauses[0].heading if clauses else term.removeprefix("other:")


def _normalize(text: str) -> str:
    text = _NUMBER_WORDS.sub(r"\1", text.lower())
    return " ".join(re.sub(r"[^a-z0-9$%.]+", " ", text).split())


def key_values(text: str) -> list[str]:
    """Return the explicit amounts, durations, dates and places in a clause."""

    text = _NUMBER_WORDS.sub(r"\1", text)
    found: list[str] = []
    for pattern in _VALUE_PATTERNS:
        for match in pattern.finditer(text):
            value = " ".join(match.group(0).replace(",", "").split())
            if value not in found:
                found.append(value)
    return found


def _canonical(values: list[str]) -> set[str]:
    return {value.lower().replace("$ ", "$") for value in values}


def _quote(text: str) -> str:
    return text if len(text) <= QUOTE_LIMIT else text[: QUOTE_LIMIT - 1].rstrip() + "…"


def _citations(document: ExtractedDocument, clauses: list[Clause]) -> list[Citation]:
    return [
        Citation(clause_id=c.id, citation=c.citation(document.name), quote=_quote(c.text))
        for c in clauses
    ]


def compare_clauses(a: list[Clause], b: list[Clause]) -> tuple[Status, str, list[str], list[str]]:
    a_text = " ".join(c.text for c in a)
    b_text = " ".join(c.text for c in b)
    a_values, b_values = key_values(a_text), key_values(b_text)
    if not a:
        return "missing", "Not found in Document A.", a_values, b_values
    if not b:
        return "missing", "Not found in Document B.", a_values, b_values
    a_norm, b_norm = _normalize(a_text), _normalize(b_text)
    if a_norm == b_norm:
        return "equivalent", SAME_TEXT, a_values, b_values
    if _canonical(a_values) != _canonical(b_values) and (a_values or b_values):
        only_a = [v for v in a_values if v.lower() not in _canonical(b_values)]
        only_b = [v for v in b_values if v.lower() not in _canonical(a_values)]
        detail = f"A: {', '.join(only_a) or 'none'} | B: {', '.join(only_b) or 'none'}"
        return "different", detail, a_values, b_values
    if sorted(_POLARITY.findall(a_norm)) != sorted(_POLARITY.findall(b_norm)):
        return (
            "needs_review",
            "Wording differs, including obligation or exception terms.",
            a_values,
            b_values,
        )
    ratio = SequenceMatcher(None, a_norm, b_norm).ratio()
    if ratio >= _SIMILAR:
        return "equivalent", "Minor wording differences; values match.", a_values, b_values
    return "needs_review", "Wording differs; values match.", a_values, b_values


def align(
    a: ExtractedDocument, b: ExtractedDocument
) -> list[tuple[str, list[Clause], list[Clause]]]:
    grouped: dict[str, tuple[list[Clause], list[Clause]]] = {}
    for clause in a.clauses:
        grouped.setdefault(term_for(clause.heading), ([], []))[0].append(clause)
    for clause in b.clauses:
        grouped.setdefault(term_for(clause.heading), ([], []))[1].append(clause)

    def order(term: str) -> tuple[int, int]:
        in_a = bool(grouped[term][0])
        clauses = grouped[term][0] if in_a else grouped[term][1]
        return (0 if in_a else 1, int(clauses[0].id[1:]))

    return [(term, *grouped[term]) for term in sorted(grouped, key=order)]


def compare_documents(a: ExtractedDocument, b: ExtractedDocument) -> ComparisonReport:
    findings: list[Finding] = []
    for term, a_clauses, b_clauses in align(a, b):
        status, detail, a_values, b_values = compare_clauses(a_clauses, b_clauses)
        findings.append(
            Finding(
                term=term,
                label=label_for(term, a_clauses or b_clauses),
                status=status,
                detail=detail,
                a=_citations(a, a_clauses),
                b=_citations(b, b_clauses),
                a_values=a_values,
                b_values=b_values,
            )
        )
    return ComparisonReport(
        id=f"cmp-{uuid.uuid4().hex[:12]}",
        created_at=datetime.now(UTC),
        document_a=a,
        document_b=b,
        reviewer="rules",
        findings=findings,
    )
