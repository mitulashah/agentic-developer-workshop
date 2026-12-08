from __future__ import annotations

import hashlib
import json
import os

import streamlit as st

from workshop_lab.contracts.compare import compare_documents
from workshop_lab.contracts.evaluation import samples_dir
from workshop_lab.contracts.extraction import get_extractor
from workshop_lab.contracts.models import STATUSES, ComparisonReport, ContractError
from workshop_lab.contracts.samples import markdown_to_pdf

EXTRACTOR_LABELS = {
    "local": "Local",
    "document-intelligence": "Azure Document Intelligence",
    "content-understanding": "Azure Content Understanding",
}
REVIEW_LABELS = {"rules": "Rules", "foundry": "Foundry agent"}
STATUS_LABELS = {
    "equivalent": "Equivalent",
    "different": "Different",
    "missing": "Missing",
    "needs_review": "Needs review",
}
STATUS_COLORS = {
    "equivalent": "green",
    "different": "red",
    "missing": "orange",
    "needs_review": "violet",
}
SAMPLE_PAIRS = {
    "Seller form vs buyer markup": ("gas-supply-seller.md", "gas-supply-buyer.md"),
    "Seller form vs reordered copy": ("gas-supply-seller.md", "gas-supply-seller-renumbered.md"),
}
UPLOAD_TYPES = {
    "local": ["pdf", "md", "txt"],
    "document-intelligence": ["pdf", "docx", "png", "jpg", "jpeg", "tiff"],
    "content-understanding": ["pdf", "docx", "png", "jpg", "jpeg", "tiff"],
}


def error_message(error: Exception) -> str:
    if isinstance(error, ContractError):
        return str(error)
    return f"Unexpected error: {type(error).__name__}."


def run_comparison(
    a: tuple[bytes, str], b: tuple[bytes, str], extractor_name: str, reviewer: str
) -> ComparisonReport:
    extractor = get_extractor(extractor_name)
    report = compare_documents(extractor.extract(*a, "A"), extractor.extract(*b, "B"))
    if reviewer == "foundry":
        from workshop_lab.contracts.agent import review_with_agent

        report = review_with_agent(report)
    return report


def _badge(status: str) -> str:
    return f":{STATUS_COLORS[status]}-badge[{STATUS_LABELS[status]}]"


def _default_extractor() -> str:
    configured = os.getenv("CONTRACTS_EXTRACTOR", "local")
    return configured if configured in EXTRACTOR_LABELS else "local"


def _default_reviewer() -> str:
    return "foundry" if os.getenv("FOUNDRY_PROJECT_ENDPOINT", "").strip() else "rules"


def _inputs(extractor: str) -> tuple[tuple[bytes, str] | None, tuple[bytes, str] | None]:
    source = st.segmented_control(
        "Documents", ["Samples", "Upload"], default="Samples", key="contracts_source"
    )
    if source == "Upload":
        types = UPLOAD_TYPES[extractor]
        left, right = st.columns(2)
        with left:
            a = st.file_uploader("Document A", type=types, key=f"contracts_a_{extractor}")
        with right:
            b = st.file_uploader("Document B", type=types, key=f"contracts_b_{extractor}")
        return (
            (a.getvalue(), a.name) if a else None,
            (b.getvalue(), b.name) if b else None,
        )
    pair = st.selectbox("Sample pair", list(SAMPLE_PAIRS), key="contracts_pair")
    a_name, b_name = SAMPLE_PAIRS[pair]
    return sample_document(a_name, extractor), sample_document(b_name, extractor)


def sample_document(name: str, extractor: str) -> tuple[bytes, str]:
    path = samples_dir() / name
    data = path.read_bytes()
    if extractor == "local":
        return data, name
    return markdown_to_pdf(data.decode("utf-8")), f"{path.stem}.pdf"


def input_signature(
    a: tuple[bytes, str] | None, b: tuple[bytes, str] | None, extractor: str, reviewer: str
) -> str:
    digest = hashlib.sha256(f"{extractor}|{reviewer}".encode())
    for document in (a, b):
        if document is None:
            digest.update(b"|none")
        else:
            digest.update(b"|" + document[1].encode() + b"|" + document[0])
    return digest.hexdigest()


def _document_line(report: ComparisonReport, side: str) -> str:
    document = report.document_a if side == "A" else report.document_b
    pages = f"{document.page_count} pages · " if document.page_count else ""
    return (
        f"**{side}** · {document.name} · {pages}{len(document.clauses)} sections · "
        f"sha256 {document.sha256[:12]}"
    )


def show_report(report: ComparisonReport, extractor: str, reviewer: str) -> None:
    counts = report.counts()
    st.caption(
        f"{report.document_a.name} vs {report.document_b.name} · "
        f"Extraction: {EXTRACTOR_LABELS.get(extractor, extractor)} · "
        f"Review: {REVIEW_LABELS.get(reviewer, reviewer)}"
    )
    if report.summary:
        st.write(report.summary)
    columns = st.columns(len(STATUSES))
    for column, status in zip(columns, STATUSES, strict=True):
        column.metric(STATUS_LABELS[status], counts[status])
    if report.findings and counts["equivalent"] == len(report.findings):
        st.success("All terms equivalent")
    selected = st.pills(
        "Show",
        list(STATUSES),
        selection_mode="multi",
        default=[s for s in STATUSES if s != "equivalent"] or list(STATUSES),
        format_func=lambda status: f"{STATUS_LABELS[status]} ({counts[status]})",
        key="contracts_filter",
    )
    shown = [f for f in report.findings if f.status in (selected or [])]
    if not shown and counts["equivalent"] != len(report.findings):
        st.info("No terms match the selected statuses.")
    for finding in shown:
        with st.expander(f"{_badge(finding.status)} {finding.label}"):
            if finding.detail:
                st.write(finding.detail)
            left, right = st.columns(2)
            for column, side, citations in (
                (left, "Document A", finding.a),
                (right, "Document B", finding.b),
            ):
                with column:
                    st.markdown(f"**{side}**")
                    if not citations:
                        st.caption("Not present")
                    for citation in citations:
                        st.caption(citation.citation)
                        st.text(citation.quote)
            if finding.reviewer == "foundry-agent":
                st.caption("Reviewed by Foundry agent")
    with st.expander("Document details"):
        st.markdown(_document_line(report, "A"))
        st.markdown(_document_line(report, "B"))
    with st.expander("Export"):
        st.download_button(
            "Download JSON",
            json.dumps(report.model_dump(mode="json"), indent=2),
            file_name=f"{report.id}.json",
            mime="application/json",
        )


def compare_view() -> None:
    extractor = st.session_state.get("contracts_extractor", _default_extractor())
    a, b = _inputs(extractor)
    with st.expander("Processing options"):
        left, right = st.columns(2)
        extractor = left.selectbox(
            "Extraction",
            list(EXTRACTOR_LABELS),
            index=list(EXTRACTOR_LABELS).index(_default_extractor()),
            format_func=EXTRACTOR_LABELS.get,
            key="contracts_extractor",
        )
        reviewer = right.selectbox(
            "Review",
            list(REVIEW_LABELS),
            index=list(REVIEW_LABELS).index(_default_reviewer()),
            format_func=REVIEW_LABELS.get,
            key="contracts_reviewer",
        )
    signature = input_signature(a, b, extractor, reviewer)
    if st.session_state.get("contracts_signature") != signature:
        st.session_state.pop("contracts_report", None)
        st.session_state["contracts_signature"] = signature
    if st.button("Compare", type="primary", disabled=a is None or b is None):
        with st.spinner("Comparing"):
            try:
                st.session_state["contracts_report"] = run_comparison(a, b, extractor, reviewer)
            except Exception as error:
                st.session_state.pop("contracts_report", None)
                st.error(error_message(error))
    report = st.session_state.get("contracts_report")
    if report is not None:
        st.divider()
        show_report(report, extractor, reviewer)


def main() -> None:
    st.set_page_config(page_title="Contract comparison", layout="wide")
    st.title("Contract comparison")
    compare_view()


if __name__ == "__main__":
    main()
