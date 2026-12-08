"""Research workbench. The loopback-only Streamlit launcher lives in the CLI."""

import asyncio
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from typing import Any

import streamlit as st

from workshop_lab.research.models import Evidence, ResearchError, ResearchResult, SourceStatus

MAX_PDF_BYTES = 20 * 1024 * 1024
LLM_VARIABLES = ("LLM_ENDPOINT", "LLM_MODEL", "LLM_API_KEY")


def missing_model_settings() -> list[str]:
    return [name for name in LLM_VARIABLES if not os.environ.get(name, "").strip()]


def redact(value: Any) -> str:
    """Never display configured credentials, including custom header values."""
    text = str(value)
    secrets = []
    for name, configured in os.environ.items():
        if any(token in name.upper() for token in ("KEY", "TOKEN", "SECRET", "PASSWORD")):
            if configured:
                secrets.append(configured)
        if "HEADER" in name.upper() and configured:
            secrets.append(configured)
            try:
                headers = json.loads(configured)
            except (ValueError, TypeError):
                continue
            if isinstance(headers, dict):
                secrets.extend(str(item) for item in headers.values() if item)
    for secret in sorted(set(secrets), key=len, reverse=True):
        text = text.replace(secret, "[redacted]")
    return re.sub(r"(?i)\bBearer\s+[^\s,;\"']+", "Bearer [redacted]", text)


def error_message(error: Exception) -> str:
    if isinstance(error, ResearchError):
        return redact(error)
    return "Operation failed. Check configuration or source availability."


def save_pdf(state_dir: Path, name: str, content: bytes) -> Path:
    """Save only size-limited PDF uploads, without trusting a browser-supplied path."""
    windows_name = PureWindowsPath(name)
    if (
        not name
        or windows_name.name != name
        or windows_name.is_absolute()
        or "/" in name
        or "\\" in name
        or windows_name.suffix.lower() != ".pdf"
    ):
        raise ResearchError("Upload a PDF filename without directories.")
    if not content or len(content) > MAX_PDF_BYTES:
        raise ResearchError("Upload a non-empty PDF no larger than 20 MiB.")
    if not content.startswith(b"%PDF-"):
        raise ResearchError("The upload does not contain a PDF header.")
    root = state_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)
    documents = root / "documents"
    documents.mkdir(exist_ok=True)
    if documents.resolve().parent != root:
        raise ResearchError(
            "The documents directory must remain inside the research state directory."
        )
    stem = re.sub(r"[^A-Za-z0-9_-]", "_", windows_name.stem)[:72] or "research"
    path = documents / f"{uuid.uuid4().hex}-{stem}.pdf"
    with path.open("xb") as output:
        output.write(content)
    return path


def evidence_rows(evidence: list[Evidence], now: datetime | None = None) -> list[dict]:
    current = now or datetime.now(timezone.utc)
    return [
        {
            "Evidence ID": item.id,
            "Source": item.source,
            "Provider": item.provider,
            "Mode": item.mode,
            "Observed at": item.observed_at.isoformat(),
            "Retrieved at": item.retrieved_at.isoformat(),
            "Age": (
                "Future timestamp — verify source clock"
                if item.observed_at > current
                else f"{(current - item.observed_at).total_seconds() / 3600:.1f} hours"
            ),
            "Units": item.units,
        }
        for item in evidence
    ]


def registry_for(state_dir: Path):
    from workshop_lab.research.sources import SourceRegistry

    return SourceRegistry(state_dir)


def ask_research(question: str, state_dir: Path) -> ResearchResult:
    from workshop_lab.research.agent import run_research

    return asyncio.run(run_research(question=question, state_dir=state_dir))


def run_evaluation(state_dir: Path, live: bool = False) -> dict:
    from workshop_lab.research.evaluation import evaluate

    return evaluate(state_dir=state_dir, live=live)


def configure_tracing(state_dir: Path):
    from workshop_lab.research.telemetry import configure_telemetry

    return configure_telemetry(state_dir)


def safe_json(value: Any) -> Any:
    if isinstance(value, dict):
        return {redact(key): safe_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [safe_json(item) for item in value]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return redact(value)


def source_rows(statuses: list[SourceStatus]) -> list[dict]:
    rows = []
    for item in statuses:
        row = item.model_dump(exclude={"detail"})
        if not item.available:
            detail = redact(item.detail).split(". ", 1)[0].split(";", 1)[0].split(": ", 1)[0]
            row["error"] = detail if len(detail) <= 160 else detail[:157] + "…"
        else:
            row["error"] = ""
        rows.append(row)
    return rows


def render_evidence(evidence: list[Evidence]) -> None:
    if not evidence:
        st.info("No evidence found.")
        return
    st.dataframe(safe_json(evidence_rows(evidence)), hide_index=True, width="stretch")
    for item in evidence:
        with st.expander(redact(f"{item.id} · {item.source} · {item.mode}")):
            st.text(redact(item.citation))
            st.write(redact(item.text))
            if item.record:
                st.json(safe_json(item.record))


def render_result(result: ResearchResult) -> None:
    st.write(redact(result.answer.summary))
    st.caption(
        redact(
            f"Trace ID: {result.trace_id} · "
            f"Model verification: {'verified call' if result.model_verified else 'not verified'}"
        )
    )
    st.write("Cited evidence IDs:", redact(", ".join(result.answer.evidence_ids)))
    if result.answer.limitations:
        st.subheader("Limitations")
        for limitation in result.answer.limitations:
            st.write(redact(f"• {limitation}"))
    with st.expander("Citations and evidence"):
        render_evidence(result.evidence)
    with st.expander("Run and tool activity"):
        if result.activity:
            st.dataframe(
                safe_json([item.model_dump() for item in result.activity]),
                hide_index=True,
                width="stretch",
            )
        else:
            st.info("No tool activity.")
        st.dataframe(safe_json(source_rows(result.sources)), hide_index=True, width="stretch")


def research_chat(state_dir: Path) -> None:
    missing = missing_model_settings()
    if missing:
        st.info("Chat unavailable: missing " + ", ".join(missing) + ".")
    history = st.session_state.setdefault("research_history", [])
    for result in history:
        with st.chat_message("user"):
            st.write(redact(result.question))
        with st.chat_message("assistant"):
            render_result(result)
    question = st.chat_input("Ask a research question", disabled=bool(missing))
    if question:
        with st.chat_message("user"):
            st.write(redact(question))
        with st.chat_message("assistant"):
            try:
                with st.status("Researching…", expanded=True) as status:
                    result = ask_research(question, state_dir)
                    status.update(label="Research complete", state="complete", expanded=False)
                history.append(result)
                render_result(result)
            except Exception as error:
                st.error(error_message(error))


def source_inspection(state_dir: Path) -> None:
    st.subheader("Source coverage")
    try:
        registry = registry_for(state_dir)
        statuses = registry.statuses()
    except Exception as error:
        st.error(error_message(error))
        return
    st.dataframe(safe_json(source_rows(statuses)), hide_index=True, width="stretch")
    if not statuses:
        st.info("No sources registered.")
        return
    with st.form("source_search"):
        source = st.selectbox("Source", [item.source for item in statuses])
        query = st.text_input("Search evidence")
        submitted = st.form_submit_button("Search source")
    if submitted:
        if not query.strip():
            st.error("Enter a source search query.")
        else:
            try:
                with st.spinner("Searching source…"):
                    st.session_state["source_evidence"] = registry.search(source, query, limit=5)
            except Exception as error:
                st.session_state.pop("source_evidence", None)
                st.error(error_message(error))
    if "source_evidence" in st.session_state:
        render_evidence(st.session_state["source_evidence"])


def document_ingestion(state_dir: Path) -> None:
    st.subheader("Index research PDFs")
    st.caption("PDF · 20 MiB maximum")
    uploaded = st.file_uploader("Research PDF", type=["pdf"])
    if st.button("Ingest and index PDF", disabled=uploaded is None):
        try:
            if uploaded is None:
                raise ResearchError("Select a PDF before indexing.")
            path = save_pdf(state_dir, uploaded.name, uploaded.getvalue())
            with st.spinner("Extracting and indexing PDF…"):
                receipt = registry_for(state_dir).documents.ingest(path)
            st.session_state["ingestion_receipt"] = receipt
            st.success("PDF indexed.")
        except Exception as error:
            st.session_state.pop("ingestion_receipt", None)
            st.error(error_message(error))
    if "ingestion_receipt" in st.session_state:
        st.json(safe_json(st.session_state["ingestion_receipt"]))


def evaluation_viewer(state_dir: Path) -> None:
    st.subheader("Local evaluations")
    missing = missing_model_settings()
    if missing:
        st.session_state["live_evaluation"] = False
    live = st.checkbox("Run live-model evaluation", disabled=bool(missing), key="live_evaluation")
    if st.button("Run evaluation"):
        try:
            if live and missing_model_settings():
                raise ResearchError(
                    "Live evaluation requires complete server-side LLM configuration."
                )
            with st.spinner("Running evaluation…"):
                report = run_evaluation(state_dir, live=live)
            st.session_state["evaluation_report"] = {
                "requested_mode": "live" if live else "control",
                "report": report,
            }
        except Exception as error:
            st.session_state.pop("evaluation_report", None)
            st.error(error_message(error))
    if "evaluation_report" in st.session_state:
        st.json(safe_json(st.session_state["evaluation_report"]))
    else:
        st.info("No evaluation results.")


def improvement_for(state_dir: Path):
    from workshop_lab.research.improvement import ImprovementStore

    return ImprovementStore(state_dir)


def parse_curated_terms(value: str) -> list[str]:
    return list(dict.fromkeys(term.strip() for term in re.split(r"[,\n]", value) if term.strip()))


def improvement_action(label: str, action) -> None:
    try:
        with st.spinner(f"{label}…"):
            receipt = action()
        st.session_state["improvement_receipt"] = receipt
        st.success(label)
    except Exception as error:
        st.session_state.pop("improvement_receipt", None)
        st.error(
            error_message(ResearchError(str(error)) if isinstance(error, ValueError) else error)
        )


def improvement_viewer(state_dir: Path) -> None:
    st.subheader("Improvement")
    try:
        store = improvement_for(state_dir)
        status = store.status()
    except Exception as error:
        st.error(error_message(error))
        return
    history = st.session_state.get("research_history", [])
    latest_trace = history[-1].trace_id if history else ""
    with st.expander("Record feedback", expanded=True):
        existing_ids = [run["trace_id"] for run in status.get("runs", [])]
        if existing_ids:
            selected = st.selectbox(
                "Existing successful run",
                ["Latest chat run / enter trace ID", *existing_ids],
            )
            if selected in existing_ids:
                latest_trace = selected
        with st.form("research_feedback"):
            trace_id = st.text_input("Run trace ID", value=latest_trace)
            rating = st.slider("Rating", min_value=1, max_value=5, value=3)
            category = st.selectbox(
                "Feedback category",
                ["wrong_source", "missing_citation", "stale_data", "calculation_error", "other"],
            )
            expected = st.text_area("Expected behavior")
            notes = st.text_area("Feedback notes")
            feedback_submitted = st.form_submit_button("Save feedback")
        if feedback_submitted:
            improvement_action(
                "Feedback saved",
                lambda: store.feedback(trace_id, rating, category, expected, notes),
            )
    with st.expander("Curate regression expectations"):
        with st.form("curate_research_case"):
            feedback_id = st.text_input("Feedback ID for curation")
            expected_ids = st.text_area("Expected evidence IDs (comma-separated or one per line)")
            required = st.text_area("Required terms (comma-separated or one per line)")
            forbidden = st.text_area("Forbidden terms (comma-separated or one per line)")
            split = st.selectbox("Case split", ["evaluation", "tuning"])
            curate_submitted = st.form_submit_button("Save curated case")
        if curate_submitted:
            improvement_action(
                "Curated case saved",
                lambda: store.curate(
                    feedback_id,
                    parse_curated_terms(expected_ids),
                    parse_curated_terms(required),
                    parse_curated_terms(forbidden),
                    split=split,
                ),
            )
    with st.expander("Prepare candidate"):
        with st.form("research_candidate"):
            name = st.text_input("Candidate name")
            guidance = st.text_area("Candidate guidance")
            retrieval_limit = st.number_input("Retrieval limit", min_value=1, max_value=10, value=5)
            tool_description = st.text_area(
                "Search tool description", value="Search the configured read-only research sources."
            )
            candidate_submitted = st.form_submit_button("Save candidate")
        if candidate_submitted:
            improvement_action(
                "Candidate saved",
                lambda: store.candidate(name, guidance, int(retrieval_limit), tool_description),
            )
    with st.expander("Compare and review"):
        missing = missing_model_settings()
        if missing:
            st.info("Comparison unavailable: missing " + ", ".join(missing) + ".")
        candidate_id = st.text_input("Candidate ID to compare")
        if st.button("Compare candidate", disabled=bool(missing)):
            improvement_action(
                "Comparison complete",
                lambda: asyncio.run(store.compare(candidate_id)),
            )
    with st.expander("Promote or roll back"):
        with st.form("promote_research_candidate"):
            promote_candidate = st.text_input("Candidate ID to promote")
            comparison_id = st.text_input("Comparison ID authorizing promotion")
            actor = st.text_input("Named human promoting candidate")
            approve = st.checkbox("I explicitly approve this candidate promotion")
            promote_submitted = st.form_submit_button("Promote candidate")
        if promote_submitted:
            if not actor.strip() or not approve:
                st.error("Provide a named human and explicit promotion approval.")
            else:
                improvement_action(
                    "Candidate promoted",
                    lambda: store.promote(promote_candidate, comparison_id, actor.strip(), approve),
                )
        with st.form("rollback_research_version"):
            version = st.text_input("Version ID to restore")
            rollback_actor = st.text_input("Named human rolling back")
            rollback_approve = st.checkbox("I explicitly approve this configuration rollback")
            rollback_submitted = st.form_submit_button("Roll back configuration")
        if rollback_submitted:
            if not rollback_actor.strip() or not rollback_approve:
                st.error("Provide a named human and explicit rollback approval.")
            else:
                improvement_action(
                    "Configuration rolled back",
                    lambda: store.rollback(version, rollback_actor.strip(), rollback_approve),
                )
    if "improvement_receipt" in st.session_state:
        st.subheader("Latest improvement action")
        st.json(safe_json(st.session_state["improvement_receipt"]))
    with st.expander("Runs, active configuration and improvement history"):
        try:
            st.json(safe_json(store.status()))
            if st.button("Prepare history export"):
                st.session_state["improvement_export"] = safe_json(store.export())
            if "improvement_export" in st.session_state:
                st.download_button(
                    "Download improvement history",
                    data=json.dumps(st.session_state["improvement_export"], indent=2),
                    file_name="research-improvement.json",
                    mime="application/json",
                )
        except Exception as error:
            st.session_state.pop("improvement_export", None)
            st.error(error_message(error))


def main() -> None:
    st.set_page_config(page_title="Trading Analytics & Research", layout="wide")
    state_dir = Path(os.environ.get("RESEARCH_STATE_DIR", ".research-lab"))
    state_key = str(state_dir.resolve())
    if st.session_state.get("research_state_directory") != state_key:
        for key in (
            "research_history",
            "source_evidence",
            "ingestion_receipt",
            "evaluation_report",
            "tracing_configured",
            "improvement_receipt",
            "improvement_export",
        ):
            st.session_state.pop(key, None)
        st.session_state["research_state_directory"] = state_key
    st.title("Trading Analytics & Research")
    if not st.session_state.get("tracing_configured"):
        try:
            configure_tracing(state_dir)
            st.session_state["tracing_configured"] = True
        except Exception as error:
            st.warning("Tracing unavailable. " + error_message(error))
    chat, sources, documents, evaluations, improvement = st.tabs(
        ["Research chat", "Sources & freshness", "PDF library", "Evaluations", "Improvement"]
    )
    with chat:
        research_chat(state_dir)
    with sources:
        source_inspection(state_dir)
    with documents:
        document_ingestion(state_dir)
    with evaluations:
        evaluation_viewer(state_dir)
    with improvement:
        improvement_viewer(state_dir)


if __name__ == "__main__":
    main()
