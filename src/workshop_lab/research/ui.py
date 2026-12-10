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

from workshop_lab.research.hosted_client import agent_mode, ask_hosted, hosted_settings
from workshop_lab.research.models import Evidence, ResearchError, ResearchResult, SourceStatus

MAX_PDF_BYTES = 20 * 1024 * 1024
LLM_VARIABLES = ("LLM_ENDPOINT", "LLM_MODEL", "LLM_API_KEY")


def missing_model_settings() -> list[str]:
    entra = os.environ.get("LLM_AUTH", "").strip().lower() == "entra"
    required = LLM_VARIABLES[:2] if entra else LLM_VARIABLES
    return [name for name in required if not os.environ.get(name, "").strip()]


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
            "Citation": item.citation,
        }
        for item in evidence
    ]


def registry_for(state_dir: Path):
    from workshop_lab.research.sources import SourceRegistry

    return SourceRegistry(state_dir)


def ask_research(
    question: str, state_dir: Path, history: list[ResearchResult] | None = None
) -> ResearchResult:
    from workshop_lab.research.agent import run_research
    from workshop_lab.research.conversation import Turn, get_memory_store

    return asyncio.run(
        run_research(
            question=question,
            state_dir=state_dir,
            history=[Turn.from_result(item) for item in history or []],
            memories=get_memory_store(state_dir).recall(question),
        )
    )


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


FEEDBACK_CATEGORIES = {
    "wrong_source": "Wrong source",
    "missing_citation": "Missing citation",
    "stale_data": "Stale data",
    "calculation_error": "Calculation error",
    "other": "Other",
}


def improvement_for(state_dir: Path):
    from workshop_lab.research.improvement import ImprovementStore

    return ImprovementStore(state_dir)


def render_evidence(evidence: list[Evidence]) -> None:
    if not evidence:
        st.info("No evidence found.")
        return
    st.dataframe(safe_json(evidence_rows(evidence)), hide_index=True, width="stretch")


def render_records(evidence: list[Evidence]) -> None:
    for item in evidence:
        st.markdown(redact(f"**{item.id}** · {item.source} · {item.mode}"))
        st.text(redact(item.citation))
        st.write(redact(item.text))
        if item.record:
            st.json(safe_json(item.record), expanded=False)


def report_issue(result: ResearchResult, state_dir: Path) -> None:
    with st.popover("Report an issue"):
        with st.form(f"issue-{result.trace_id}"):
            category = st.selectbox(
                "Issue", list(FEEDBACK_CATEGORIES), format_func=FEEDBACK_CATEGORIES.get
            )
            rating = st.slider("Rating", min_value=1, max_value=5, value=2)
            expected = st.text_area("Expected answer")
            notes = st.text_area("Notes")
            submitted = st.form_submit_button("Submit")
        if submitted:
            try:
                if not expected.strip():
                    raise ResearchError("Describe the expected answer.")
                receipt = improvement_for(state_dir).feedback(
                    result.trace_id, rating, category, expected.strip(), notes.strip()
                )
                st.success(redact(f"Reported · {receipt['id']}"))
            except Exception as error:
                st.error(
                    error_message(
                        ResearchError(str(error)) if isinstance(error, ValueError) else error
                    )
                )


def render_result(result: ResearchResult, state_dir: Path | None = None) -> None:
    st.write(redact(result.answer.summary))
    if result.answer.limitations:
        st.markdown("**Limitations**")
        for limitation in result.answer.limitations:
            st.write(redact(f"• {limitation}"))
    cited = set(result.answer.evidence_ids)
    render_evidence([item for item in result.evidence if item.id in cited] or result.evidence)
    with st.expander("Run details"):
        st.caption(
            redact(
                f"Trace ID: {result.trace_id} · "
                f"Model call: {'verified' if result.model_verified else 'not verified'}"
            )
        )
        if result.activity:
            st.dataframe(
                safe_json([item.model_dump() for item in result.activity]),
                hide_index=True,
                width="stretch",
            )
        else:
            st.info("No tool activity.")
        if result.sources:
            st.dataframe(safe_json(source_rows(result.sources)), hide_index=True, width="stretch")
        render_records(result.evidence)
    if state_dir is not None:
        report_issue(result, state_dir)


def research_view(state_dir: Path) -> None:
    mode = agent_mode()
    if mode == "hosted":
        try:
            endpoint, name = hosted_settings()
            st.caption(redact(f"Agent: Foundry hosted · {name} · {endpoint}"))
        except ResearchError as error:
            st.error(error_message(error))
            return
    else:
        st.caption("Agent: local · runs on this machine")
    missing = missing_model_settings() if mode == "local" else []
    if missing:
        st.info("Chat unavailable: missing " + ", ".join(missing) + ".")
    history = st.session_state.setdefault("research_history", [])
    if history and st.button("New conversation"):
        history.clear()
        st.session_state.pop("hosted_response_id", None)
        st.rerun()
    for result in history:
        with st.chat_message("user"):
            st.write(redact(result.question))
        with st.chat_message("assistant"):
            render_result(result, state_dir if mode == "local" else None)
    question = st.chat_input("Ask a research question", disabled=bool(missing))
    if question:
        with st.chat_message("user"):
            st.write(redact(question))
        with st.chat_message("assistant"):
            try:
                with st.status("Researching…", expanded=True) as status:
                    if mode == "hosted":
                        payload = ask_hosted(question, st.session_state.get("hosted_response_id"))
                        result = ResearchResult.model_validate(payload)
                        st.session_state["hosted_response_id"] = payload["response_id"]
                    else:
                        result = ask_research(question, state_dir, list(history))
                    status.update(label="Research complete", state="complete", expanded=False)
                history.append(result)
                render_result(result, state_dir if mode == "local" else None)
            except Exception as error:
                st.error(error_message(error))


def sources_view(state_dir: Path) -> None:
    if agent_mode() == "hosted":
        st.caption(
            "Local source inspection and PDF ingestion. Files added here are not uploaded "
            "to the hosted agent; its sources and state are separate."
        )
    try:
        registry = registry_for(state_dir)
        statuses = registry.statuses()
    except Exception as error:
        st.error(error_message(error))
        return
    st.dataframe(safe_json(source_rows(statuses)), hide_index=True, width="stretch")
    if statuses:
        with st.form("source_search"):
            left, right = st.columns([1, 3])
            source = left.selectbox("Source", [item.source for item in statuses])
            query = right.text_input("Search evidence")
            submitted = st.form_submit_button("Search", type="primary")
        if submitted:
            if not query.strip():
                st.session_state.pop("source_evidence", None)
                st.error("Enter a search query.")
            else:
                try:
                    with st.spinner("Searching…"):
                        st.session_state["source_evidence"] = registry.search(
                            source, query, limit=5
                        )
                except Exception as error:
                    st.session_state.pop("source_evidence", None)
                    st.error(error_message(error))
        if "source_evidence" in st.session_state:
            evidence = st.session_state["source_evidence"]
            render_evidence(evidence)
            if evidence:
                with st.expander("Records"):
                    render_records(evidence)
    st.subheader("Research PDFs")
    uploaded = st.file_uploader("PDF", type=["pdf"], max_upload_size=20)
    if st.button("Add PDF", disabled=uploaded is None):
        try:
            if uploaded is None:
                raise ResearchError("Select a PDF.")
            path = save_pdf(state_dir, uploaded.name, uploaded.getvalue())
            with st.spinner("Indexing…"):
                receipt = registry_for(state_dir).documents.ingest(path)
            st.session_state["ingestion_receipt"] = {
                "file": uploaded.name,
                "pages": receipt.get("pages", 0),
                "chunks": receipt.get("chunks", 0),
                "retrieval": receipt.get("retrieval", "lexical"),
                "indexer_run": receipt.get("indexer_run", ""),
            }
        except Exception as error:
            st.session_state.pop("ingestion_receipt", None)
            st.error(error_message(error))
    receipt = st.session_state.get("ingestion_receipt")
    if receipt and receipt.get("retrieval") == "foundry-iq":
        run = receipt.get("indexer_run") or "requested"
        st.success(redact(f"{receipt['file']} uploaded · indexer run {run} · Foundry IQ"))
    elif receipt:
        message = (
            f"{receipt['file']} indexed · {receipt['pages']} pages · {receipt['chunks']} chunks"
        )
        if receipt["chunks"]:
            st.success(redact(message))
        else:
            st.warning(redact(f"{receipt['file']}: no text found"))


def evaluation_rows(report: dict) -> list[dict]:
    rows = []
    for item in [*report.get("controls", []), *report.get("live_cases", [])]:
        if item.get("passed"):
            continue
        if item.get("status") == "incompatible":
            rows.append(
                {
                    "Case": item.get("id", ""),
                    "Score": "not scored",
                    "Failed checks": "incompatible data: " + "; ".join(item["incompatible"]),
                }
            )
            continue
        if item.get("status") == "content_filtered":
            rows.append(
                {
                    "Case": item.get("id", ""),
                    "Score": "not scored",
                    "Failed checks": f"blocked by provider content filter "
                    f"({item['content_filtered']['stage']} call)",
                }
            )
            continue
        minimum = item.get("minimum_score", 0)
        failed = [
            name
            for name, value in item.get("metrics", {}).items()
            if value is False
            or (not isinstance(value, bool) and isinstance(value, (int, float)) and value < minimum)
        ]
        if not failed:
            failed = [
                problem
                for run in item.get("runs", [])
                for problem in (run.get("error_type"), run.get("judge_error"))
                if problem
            ]
        score = item.get("score")
        rows.append(
            {
                "Case": item.get("id", ""),
                "Score": "not scored"
                if score is None
                else f"{score:.2f} / {item.get('minimum_score', 0):.2f}",
                "Failed checks": ", ".join(failed) or item.get("error_type", "precondition"),
            }
        )
    return rows


def evaluation_view(state_dir: Path) -> None:
    if agent_mode() == "hosted":
        st.caption("Evaluations run locally, not against the hosted agent.")
    missing = missing_model_settings()
    if missing:
        st.session_state["live_evaluation"] = False
    live = st.checkbox("Include live-model cases", disabled=bool(missing), key="live_evaluation")
    if st.button("Run evaluation"):
        try:
            if live and missing_model_settings():
                raise ResearchError("Live evaluation requires the model settings.")
            with st.spinner("Running evaluation…"):
                st.session_state["evaluation_report"] = run_evaluation(state_dir, live=live)
        except Exception as error:
            st.session_state.pop("evaluation_report", None)
            st.error(error_message(error))
    report = st.session_state.get("evaluation_report")
    if report:
        summary = f"{report.get('passed', 0)}/{report.get('total', 0)} cases passed"
        (st.success if report.get("all_passed") else st.error)(summary)
        rows = evaluation_rows(report)
        if rows:
            st.dataframe(safe_json(rows), hide_index=True, width="stretch")


def main() -> None:
    st.set_page_config(page_title="Trading Analytics & Research", layout="wide")
    state_dir = Path(os.environ.get("RESEARCH_STATE_DIR", ".research-lab"))
    try:
        mode = agent_mode()
    except ResearchError as error:
        st.error(error_message(error))
        return
    state_key = (
        str(state_dir.resolve()),
        mode,
        os.getenv("FOUNDRY_PROJECT_ENDPOINT", "") if mode == "hosted" else "",
        os.getenv("FOUNDRY_AGENT_NAME", "") if mode == "hosted" else "",
    )
    if st.session_state.get("research_state_directory") != state_key:
        for key in (
            "research_history",
            "hosted_response_id",
            "source_evidence",
            "ingestion_receipt",
            "evaluation_report",
            "tracing_configured",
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
    research, sources = st.tabs(["Research", "Sources"])
    with research:
        research_view(state_dir)
    with sources:
        sources_view(state_dir)
    with st.expander("Workshop tools"):
        evaluation_view(state_dir)


if __name__ == "__main__":
    main()
