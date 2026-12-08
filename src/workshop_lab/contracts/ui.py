from __future__ import annotations

import json
import os

import streamlit as st

from workshop_lab.contracts.compare import compare_documents
from workshop_lab.contracts.evaluation import evaluate, samples_dir
from workshop_lab.contracts.extraction import get_extractor
from workshop_lab.contracts.models import STATUSES, ComparisonReport, ContractError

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
UPLOAD_TYPES = ["pdf", "md", "txt", "docx", "png", "jpg", "jpeg", "tiff"]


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


def _inputs() -> tuple[tuple[bytes, str] | None, tuple[bytes, str] | None]:
    source = st.segmented_control(
        "Documents", ["Samples", "Upload"], default="Samples", key="contracts_source"
    )
    if source == "Upload":
        left, right = st.columns(2)
        with left:
            a = st.file_uploader("Document A", type=UPLOAD_TYPES, key="contracts_a")
        with right:
            b = st.file_uploader("Document B", type=UPLOAD_TYPES, key="contracts_b")
        st.caption("Local extraction reads PDF, Markdown and text. 20 MB maximum per file.")
        return (
            (a.getvalue(), a.name) if a else None,
            (b.getvalue(), b.name) if b else None,
        )
    pair = st.selectbox("Sample pair", list(SAMPLE_PAIRS), key="contracts_pair")
    directory = samples_dir()
    a_name, b_name = SAMPLE_PAIRS[pair]
    return (
        ((directory / a_name).read_bytes(), a_name),
        ((directory / b_name).read_bytes(), b_name),
    )


def _document_line(report: ComparisonReport, side: str) -> str:
    document = report.document_a if side == "A" else report.document_b
    pages = f"{document.page_count} pages · " if document.page_count else ""
    return (
        f"**{side}** · {document.name} · {pages}{len(document.clauses)} sections · "
        f"{EXTRACTOR_LABELS.get(document.provider, document.provider)} · "
        f"sha256 {document.sha256[:12]}"
    )


def show_report(report: ComparisonReport) -> None:
    counts = report.counts()
    columns = st.columns(len(STATUSES))
    for column, status in zip(columns, STATUSES, strict=True):
        column.metric(STATUS_LABELS[status], counts[status])
    st.caption(_document_line(report, "A"))
    st.caption(_document_line(report, "B"))
    selected = st.pills(
        "Show",
        list(STATUSES),
        selection_mode="multi",
        default=[s for s in STATUSES if s != "equivalent"] or list(STATUSES),
        format_func=lambda status: f"{STATUS_LABELS[status]} ({counts[status]})",
        key="contracts_filter",
    )
    shown = [f for f in report.findings if f.status in (selected or [])]
    if not shown:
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
    st.download_button(
        "Download JSON",
        json.dumps(report.model_dump(mode="json"), indent=2),
        file_name=f"{report.id}.json",
        mime="application/json",
    )


def compare_view() -> None:
    a, b = _inputs()
    left, right = st.columns(2)
    with left:
        extractor = st.selectbox(
            "Extraction",
            list(EXTRACTOR_LABELS),
            index=list(EXTRACTOR_LABELS).index(
                os.getenv("CONTRACTS_EXTRACTOR", "local")
                if os.getenv("CONTRACTS_EXTRACTOR", "local") in EXTRACTOR_LABELS
                else "local"
            ),
            format_func=EXTRACTOR_LABELS.get,
            key="contracts_extractor",
        )
    with right:
        reviewer = st.selectbox(
            "Review", list(REVIEW_LABELS), format_func=REVIEW_LABELS.get, key="contracts_reviewer"
        )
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
        show_report(report)


def evaluation_view() -> None:
    if st.button("Run evaluations", key="contracts_evaluate"):
        with st.spinner("Running"):
            try:
                st.session_state["contracts_evaluation"] = evaluate()
            except Exception as error:
                st.session_state.pop("contracts_evaluation", None)
                st.error(error_message(error))
    result = st.session_state.get("contracts_evaluation")
    if result is None:
        st.caption("Runs the sample cases with local extraction and rules.")
        return
    summary = f"{result['cases_passed']}/{result['cases']} cases · "
    summary += f"{result['checks_passed']}/{result['checks']} checks"
    (st.success if result["passed"] else st.error)(summary)
    st.dataframe(
        [
            {
                "Case": case["id"],
                "Passed": case["passed"],
                "Checks": f"{sum(c['passed'] for c in case['checks'])}/{len(case['checks'])}",
                "Error": case.get("error", ""),
            }
            for case in result["results"]
        ],
        hide_index=True,
        width="stretch",
    )
    failed = [
        {"Case": case["id"], **check}
        for case in result["results"]
        for check in case["checks"]
        if not check["passed"]
    ]
    if failed:
        st.dataframe(failed, hide_index=True, width="stretch")


def main() -> None:
    st.set_page_config(page_title="Contract comparison", layout="wide")
    st.title("Contract comparison")
    compare, evaluations = st.tabs(["Compare", "Evaluations"])
    with compare:
        compare_view()
    with evaluations:
        evaluation_view()


if __name__ == "__main__":
    main()
