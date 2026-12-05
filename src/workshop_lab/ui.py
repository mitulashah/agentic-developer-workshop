import asyncio
import os
import sqlite3
import sys
import time
import uuid
from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st
from pydantic import ValidationError

from workshop_lab.domain import CargoBook
from workshop_lab.engine import Lab
from workshop_lab.knowledge import Knowledge
from workshop_lab.live import LiveSettings
from workshop_lab.models import (
    DEMO_IDENTITIES,
    ApprovalRequired,
    Draft,
    LabError,
    Principal,
    Request,
    RunResult,
    SourceUnavailable,
    demo_principal,
)
from workshop_lab.store import Store
from workshop_lab.telemetry import Telemetry


def launch(state_dir: Path, port: int) -> int:
    from streamlit.web import cli

    os.environ["WORKSHOP_LAB_STATE_DIR"] = str(state_dir.resolve())
    sys.argv = [
        "streamlit",
        "run",
        str(Path(__file__)),
        "--server.address=127.0.0.1",
        f"--server.port={port}",
        "--server.headless=true",
        "--browser.gatherUsageStats=false",
        "--theme.base=light",
        "--theme.primaryColor=#b11f4b",
        "--theme.backgroundColor=#f7f4ef",
        "--theme.secondaryBackgroundColor=#f5f5f5",
        "--theme.textColor=#242424",
    ]
    return int(cli.main() or 0)


def findings_table(draft: Draft) -> None:
    st.dataframe(
        [
            {
                "Finding": finding.code,
                "Expected": finding.expected,
                "Observed": finding.observed,
                "Evidence": ", ".join(finding.sources),
            }
            for finding in draft.assessment.findings
        ],
        hide_index=True,
        width="stretch",
    )


def cargo_review(lab: Lab, principal: Principal, configured: bool, session: str) -> None:
    cargos = [
        item.cargo_id
        for item in lab.knowledge.book.data.nominations
        if item.desk in principal.roles
    ]
    if not cargos:
        st.warning("This demo persona has no cargo access.")
        return
    cargo_id = st.selectbox("Cargo", cargos, key=f"cargo:{principal.name}")
    nomination = lab.knowledge.book.nomination(cargo_id, principal)
    st.subheader("Nomination and contract")
    try:
        contract = lab.knowledge.book.contract(nomination.contract_id, principal)
        st.dataframe(
            [
                {"Term": "Grade", "Contract": contract.grade, "Nomination": nomination.grade},
                {
                    "Term": "Quantity",
                    "Contract": str(contract.quantity),
                    "Nomination": str(nomination.quantity),
                },
                {"Term": "Unit", "Contract": contract.unit, "Nomination": nomination.unit},
                {
                    "Term": "Loading",
                    "Contract": f"{contract.window_start} to {contract.window_end}",
                    "Nomination": str(nomination.loading_date),
                },
                {
                    "Term": "Terminal",
                    "Contract": contract.load_terminal,
                    "Nomination": nomination.load_terminal,
                },
            ],
            hide_index=True,
            width="stretch",
        )
        st.caption(
            f"{nomination.id} / {contract.id}. Contract tolerance: {contract.tolerance_pct}%. "
            "Terminal comparison is a Day 3 extension, not a baseline check."
        )
    except SourceUnavailable as error:
        st.error(f"{error.code}: {error}")
        st.json(nomination.model_dump(mode="json"), expanded=False)
    st.subheader("Ask the agent")
    with st.form(f"agent:{principal.name}:{cargo_id}"):
        question = st.text_area(
            "Review question",
            value="Explain the discrepancies and the next review step.",
            max_chars=900,
        )
        review = st.form_submit_button("Review cargo", disabled=not configured)
        draft = st.form_submit_button("Draft exception", disabled=not configured)
    result_key = f"result:{principal.name}:{cargo_id}"
    if review or draft:
        st.session_state.pop(result_key, None)
        action = "Draft an exception" if draft else "Review"
        with st.spinner("Calling the LLM and checking its decision..."):
            st.session_state[result_key] = asyncio.run(
                lab.run(Request(principal, session, f"{action} for {cargo_id}. {question}"))
            )
    result: RunResult | None = st.session_state.get(result_key)
    if result is not None:
        st.write("Agent response")
        st.text(result.answer)
        if result.error is not None:
            st.error(f"{result.error}: no case was recorded.")
        else:
            st.caption(f"Status: {result.status}. Evidence: {', '.join(result.citations)}")
        if result.draft is not None:
            st.info(
                "Draft saved. Switch to reviewer and open Review & record. "
                "No exception case has been recorded yet."
            )
            st.code(result.draft.id, language=None)


def review_queue(lab: Lab, principal: Principal) -> None:
    drafts = lab.store.list_drafts(principal)
    st.subheader("Review & record")
    st.caption("Review the exact findings, approve separately, then let the owner record the case.")
    if not drafts:
        st.info("No visible drafts yet. Ask the agent to draft an exception from Cargo review.")
        return
    st.dataframe(
        [
            {
                "Cargo": draft.assessment.cargo_id,
                "Owner": draft.owner,
                "Status": "EXPIRED"
                if draft.status != "EXECUTED" and time.time() >= draft.expires_at
                else draft.status,
                "Approver": draft.approver or "Not approved",
                "Draft": draft.id,
            }
            for draft in drafts
        ],
        hide_index=True,
        width="stretch",
    )
    by_id = {draft.id: draft for draft in drafts}
    identifier = st.selectbox(
        "Draft to review",
        list(by_id),
        key=f"draft:{principal.name}",
        format_func=lambda key: (
            f"{by_id[key].assessment.cargo_id} | {by_id[key].owner} | {key[-8:]}"
        ),
    )
    draft = by_id[identifier]
    st.write(draft.summary)
    findings_table(draft)
    expiry = datetime.fromtimestamp(draft.expires_at, timezone.utc).isoformat()
    st.caption(
        f"Owner: {draft.owner}. Desk: {draft.desk}. Expires: {expiry}. "
        f"Check version: {draft.assessment.check_version}."
    )
    with st.expander("Exact reviewed payload and fingerprint"):
        st.json(asdict(draft))
    expired = time.time() >= draft.expires_at
    if expired and draft.status != "EXECUTED":
        st.warning("This draft expired. Request a new draft and review it again.")
    reviewed = st.checkbox(
        "I reviewed these findings and the exact case payload.",
        key=f"reviewed:{principal.name}:{draft.id}:{draft.fingerprint}",
    )
    can_approve = (
        "approver" in principal.roles
        and draft.owner != principal.name
        and draft.status == "PROPOSED"
        and not expired
    )
    if st.button(
        "Approve reviewed draft",
        disabled=not (can_approve and reviewed),
        key=f"approve:{principal.name}:{draft.id}:{draft.fingerprint}",
    ):
        if not can_approve or not reviewed:
            raise ApprovalRequired("Review and confirm this exact unexpired proposed draft first.")
        with lab.telemetry.tracer.start_as_current_span(
            "application.approve", record_exception=False
        ):
            lab.store.approve(draft.id, draft.fingerprint, principal)
        st.session_state[f"notice:{principal.name}"] = "Draft approved. The owner must record it."
        st.rerun()
    if draft.status == "APPROVED":
        st.info(f"Approved by {draft.approver}. Only {draft.owner} can record this case.")
    can_record = (
        draft.owner == principal.name
        and "requester" in principal.roles
        and (draft.status == "EXECUTED" or (draft.status == "APPROVED" and not expired))
    )
    label = "Recover recorded case" if draft.status == "EXECUTED" else "Record approved case"
    if st.button(
        label,
        disabled=not can_record,
        key=f"record:{principal.name}:{draft.id}:{draft.fingerprint}",
    ):
        case = lab.execute(draft.id, principal)
        st.session_state[f"notice:{principal.name}"] = f"Recorded local exception case: {case.id}"
        st.rerun()
    st.caption("These actions do not accept a commercial deviation or amend a nomination.")


def recorded_cases(store: Store, principal: Principal) -> None:
    cases = store.list_cases(principal)
    st.subheader("Recorded exception cases")
    if not cases:
        st.info("No visible cases recorded. Approved drafts still need the owner's Record action.")
        return
    st.dataframe(
        [
            {
                "Case": case.id,
                "Cargo": case.assessment.cargo_id,
                "Owner": case.owner,
                "Desk": case.desk,
                "Draft": case.draft_id,
            }
            for case in cases
        ],
        hide_index=True,
        width="stretch",
    )
    with st.expander("Saved case details"):
        for case in cases:
            st.json(asdict(case), expanded=False)


def main() -> None:
    st.set_page_config(page_title="Supply & Trading cargo review", layout="wide")
    st.title("Supply & Trading cargo review")
    st.caption(
        "Local synthetic workshop. Persona selection is not sign-in. "
        "Recording a case is not trade execution or shipping approval."
    )
    with st.sidebar:
        principal = demo_principal(
            st.selectbox("Demo persona", list(DEMO_IDENTITIES), key="persona")
        )
        st.caption("Use trader to request, reviewer to approve, then trader to record.")
        configured = True
        try:
            settings = LiveSettings.from_environment()
            st.success("LLM configured")
            st.caption(f"Model: {settings.model}")
        except LabError as error:
            configured = False
            st.warning("Configure the LLM in .env to use the agent.")
            st.caption(f"{error.code}: {error}")
        state_dir = Path(os.environ.get("WORKSHOP_LAB_STATE_DIR", "artifacts"))
        st.caption(f"SQLite state: {state_dir / 'supply-trading.sqlite'}")
        st.button("Refresh saved state")
    session = st.session_state.setdefault("conversation_session", "ui-" + uuid.uuid4().hex)
    notice = st.session_state.pop(f"notice:{principal.name}", None)
    if notice:
        st.success(notice)
    try:
        with (
            closing(Telemetry(state_dir / "traces.jsonl")) as telemetry,
            closing(Store(state_dir / "supply-trading.sqlite")) as store,
        ):
            lab = Lab(store, telemetry, Knowledge(book=CargoBook.load()))
            cargo_tab, review_tab, cases_tab = st.tabs(
                ["Cargo review", "Review & record", "Cases"], key="navigation", on_change="rerun"
            )
            with cargo_tab:
                cargo_review(lab, principal, configured, session)
            with review_tab:
                review_queue(lab, principal)
            with cases_tab:
                recorded_cases(store, principal)
    except (LabError, ValueError, ValidationError, OSError, sqlite3.Error) as error:
        code = error.code if isinstance(error, LabError) else "INPUT_OR_ENVIRONMENT_ERROR"
        st.error(f"{code}: {error}")


if __name__ == "__main__":
    main()
