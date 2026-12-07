import asyncio
import os
import sqlite3
import sys
import time
import uuid
from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timezone
from html import escape
from pathlib import Path

import streamlit as st
from pydantic import ValidationError

from workshop_lab.domain import CargoBook, Contract, Nomination
from workshop_lab.engine import Lab
from workshop_lab.knowledge import Knowledge
from workshop_lab.live import LiveSettings
from workshop_lab.models import (
    DEMO_IDENTITIES,
    ApprovalRequired,
    Assessment,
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
        "--theme.primaryColor=#a32148",
        "--theme.backgroundColor=#ffffff",
        "--theme.secondaryBackgroundColor=#f4f6f8",
        "--theme.textColor=#202936",
    ]
    return int(cli.main() or 0)


def status_badge(label: str, tone: str = "") -> str:
    return f'<span class="desk-status desk-status--{escape(tone)}">{escape(label)}</span>'


def draft_status(draft: Draft) -> str:
    if draft.status != "EXECUTED" and time.time() >= draft.expires_at:
        return "Expired"
    return {
        "PROPOSED": "Awaiting review",
        "APPROVED": "Ready to record",
        "EXECUTED": "Recorded",
    }.get(draft.status, draft.status)


def comparison_table(contract: Contract, nomination: Nomination, assessment: Assessment) -> None:
    codes = {finding.code for finding in assessment.findings}
    quantity_codes = {"QUANTITY_ABOVE_TOLERANCE", "QUANTITY_BELOW_TOLERANCE"}
    rows = [
        ("Grade", contract.grade, nomination.grade, "GRADE_MISMATCH" in codes, "Matched"),
        (
            "Quantity",
            f"{contract.quantity:,} {contract.unit}",
            f"{nomination.quantity:,} {nomination.unit}",
            bool(codes & quantity_codes),
            "Not checked" if "UNIT_MISMATCH" in codes else "Within tolerance",
        ),
        ("Unit", contract.unit, nomination.unit, "UNIT_MISMATCH" in codes, "Matched"),
        (
            "Loading",
            f"{contract.window_start:%d %b %Y} - {contract.window_end:%d %b %Y}",
            f"{nomination.loading_date:%d %b %Y}",
            "LOADING_WINDOW_MISMATCH" in codes,
            "Within window",
        ),
        ("Terminal", contract.load_terminal, nomination.load_terminal, False, "Not checked"),
    ]
    body = ""
    for term, expected, observed, mismatch, matched_label in rows:
        label = "Discrepancy" if mismatch else matched_label
        tone = "warning" if mismatch else "" if label == "Not checked" else "success"
        detail = f"Tolerance: {contract.tolerance_pct}%" if term == "Quantity" else ""
        body += (
            f'<tr><th scope="row">{escape(term)}</th>'
            f"<td>{escape(expected)}<small>{escape(detail)}</small></td>"
            f'<td class="{"desk-discrepancy" if mismatch else ""}">{escape(observed)}</td>'
            f"<td>{status_badge(label, tone)}</td></tr>"
        )
    st.html(
        '<div class="desk-table-scroll" tabindex="0" aria-label="Cargo term comparison">'
        '<table class="desk-comparison"><thead><tr>'
        '<th scope="col">Term</th><th scope="col">Contract</th>'
        '<th scope="col">Nomination</th><th scope="col">Check</th>'
        f"</tr></thead><tbody>{body}</tbody></table></div>"
    )


def findings_table(draft: Draft) -> None:
    body = "".join(
        "<tr>"
        f'<th scope="row">{escape(finding.code.replace("_", " ").capitalize())}'
        f"<small>{escape(', '.join(finding.sources))}</small></th>"
        f"<td>{escape(finding.expected)}</td>"
        f'<td class="desk-discrepancy">{escape(finding.observed)}</td></tr>'
        for finding in draft.assessment.findings
    )
    st.html(
        '<div class="desk-table-scroll" tabindex="0" aria-label="Draft findings">'
        '<table class="desk-comparison desk-findings"><thead><tr>'
        '<th scope="col">Finding / evidence</th>'
        '<th scope="col">Expected</th><th scope="col">Observed</th></tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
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
    with st.container(key="cargo_layout"):
        source, agent = st.columns([2.2, 1], gap="large")
        with source:
            cargo_id = st.selectbox("Cargo", cargos, key=f"cargo:{principal.name}")
            nomination = lab.knowledge.book.nomination(cargo_id, principal)
            st.html(
                f'<h2 class="desk-cargo-title">{escape(nomination.vessel)}</h2>'
                f'<p class="desk-cargo-meta">{escape(nomination.grade)} &middot; '
                f"{escape(nomination.id)} &middot; {escape(nomination.contract_id)}</p>"
            )
            try:
                contract = lab.knowledge.book.contract(nomination.contract_id, principal)
                assessment = lab.knowledge.book.assess(cargo_id, principal)
                count = len(assessment.findings)
                label = f"{count} discrepancies" if count else "Within checked terms"
                st.html(
                    '<div class="desk-heading"><h3>Nomination vs. contract</h3>'
                    f"{status_badge(label, 'warning' if count else 'success')}</div>"
                )
                comparison_table(contract, nomination, assessment)
                st.caption(
                    "Python checks grade, unit, quantity and loading window. "
                    "Terminal comparison is a Day 3 extension, not a baseline check."
                )
                with st.expander("Source records"):
                    st.json(contract.model_dump(mode="json"), expanded=False)
                    st.json(nomination.model_dump(mode="json"), expanded=False)
            except SourceUnavailable as error:
                st.error(f"{error.code}: {error}")
                st.json(nomination.model_dump(mode="json"), expanded=False)
        with agent, st.container(border=True, key="agent_panel"):
            st.subheader("Cargo agent")
            st.caption("Explain the findings or prepare an exception for human review.")
            if not configured:
                st.html(status_badge("Agent not connected", "warning"))
                st.caption("Add your LLM connection in .env to enable these actions.")
                with st.expander("Connection setup"):
                    st.code("LLM_ENDPOINT=...\nLLM_MODEL=...\nLLM_API_KEY=...", language="dotenv")
                    st.caption(
                        "Use a Chat Completions base URL ending in /v1/. "
                        "Keep the key server-side and restart the UI after configuring it."
                    )
            with st.form(f"agent:{principal.name}:{cargo_id}"):
                question = st.text_area(
                    "Review question",
                    value="Explain the discrepancies and the next review step.",
                    max_chars=900,
                    height=120,
                )
                draft = st.form_submit_button(
                    "Draft exception", disabled=not configured, type="primary", width="stretch"
                )
                review = st.form_submit_button(
                    "Review cargo", disabled=not configured, width="stretch"
                )
            st.caption("Drafting saves a proposal. Nothing is recorded until a human approves.")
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
        st.subheader("Agent response")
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
    st.caption("Independent approval first. The draft owner records the case.")
    if not drafts:
        st.html(
            '<div class="desk-empty"><h3>No drafts to review</h3>'
            "<p>Open Cargo review and choose Draft exception. "
            "Then switch to reviewer to inspect and approve the proposal. "
            "You'll only see drafts available to your persona.</p></div>"
        )
        return
    st.dataframe(
        [
            {
                "Cargo": draft.assessment.cargo_id,
                "Owner": draft.owner,
                "Status": draft_status(draft),
                "Approver": draft.approver or "Not approved",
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
    expired = time.time() >= draft.expires_at
    can_approve = (
        "approver" in principal.roles
        and draft.owner != principal.name
        and draft.status == "PROPOSED"
        and not expired
    )
    can_record = (
        draft.owner == principal.name
        and "requester" in principal.roles
        and (draft.status == "EXECUTED" or (draft.status == "APPROVED" and not expired))
    )
    status = draft_status(draft)
    tone = "success" if status in {"Ready to record", "Recorded"} else "warning"
    with st.container(key="review_layout"):
        detail, actions = st.columns([2.2, 1], gap="large")
        with detail:
            st.html(
                '<div class="desk-heading">'
                f"<h3>{escape(draft.assessment.cargo_id)} exception</h3>"
                f"{status_badge(status, tone)}"
                "</div>"
            )
            st.write(draft.summary)
            findings_table(draft)
            expiry = datetime.fromtimestamp(draft.expires_at, timezone.utc)
            st.caption(
                f"Owner: {draft.owner} | {draft.desk.capitalize()} desk | "
                f"Expiry: {expiry:%d %b %Y, %H:%M} UTC | "
                f"Check: {draft.assessment.check_version}"
            )
            with st.expander("Exact reviewed payload and fingerprint"):
                st.json(asdict(draft))
        with actions, st.container(border=True, key="review_actions"):
            st.subheader("Human review")
            approval_detail = (
                f"Approved by {draft.approver}."
                if draft.approver
                else "A separate reviewer must approve this exact draft."
            )
            st.html(
                '<div class="desk-step"><strong>1. Independent approval</strong>'
                f"<p>{escape(approval_detail)}</p></div>"
                '<div class="desk-step"><strong>2. Record the case</strong>'
                f"<p>Only {escape(draft.owner)} can record it. "
                "Approval does not record a case.</p></div>"
            )
            if expired and draft.status != "EXECUTED":
                st.warning("This draft expired. Request a new draft and review it again.")
            elif draft.status == "PROPOSED" and draft.owner == principal.name:
                st.caption("Switch to reviewer for independent approval.")
            reviewed = st.checkbox(
                "I reviewed these findings and the exact case payload.",
                key=f"reviewed:{principal.name}:{draft.id}:{draft.fingerprint}",
            )
            if st.button(
                "Approve reviewed draft",
                disabled=not (can_approve and reviewed),
                key=f"approve:{principal.name}:{draft.id}:{draft.fingerprint}",
                type="primary" if can_approve else "secondary",
                width="stretch",
            ):
                if not can_approve or not reviewed:
                    raise ApprovalRequired(
                        "Review and confirm this exact unexpired proposed draft first."
                    )
                with lab.telemetry.tracer.start_as_current_span(
                    "application.approve", record_exception=False
                ):
                    lab.store.approve(draft.id, draft.fingerprint, principal)
                st.session_state[f"notice:{principal.name}"] = (
                    "Draft approved. The owner must record it."
                )
                st.rerun()
            label = (
                "Recover recorded case" if draft.status == "EXECUTED" else "Record approved case"
            )
            if st.button(
                label,
                disabled=not can_record,
                key=f"record:{principal.name}:{draft.id}:{draft.fingerprint}",
                type="primary" if can_record else "secondary",
                width="stretch",
            ):
                case = lab.execute(draft.id, principal)
                st.session_state[f"notice:{principal.name}"] = (
                    f"Recorded local exception case: {case.id}"
                )
                st.rerun()
            st.caption("No trade execution, commercial waiver or nomination amendment.")


def recorded_cases(store: Store, principal: Principal) -> None:
    cases = store.list_cases(principal)
    st.subheader("Recorded exception cases")
    if not cases:
        st.html(
            '<div class="desk-empty"><h3>Your exception register is empty</h3>'
            "<p>Cases appear here after an approved draft is recorded by its owner. "
            "A saved draft or an approval alone won't create a case.</p></div>"
        )
        return
    st.caption(
        "Saved in local SQLite. Recovering a draft returns its existing case, not a duplicate."
    )
    st.dataframe(
        [
            {
                "Case": case.id,
                "Cargo": case.assessment.cargo_id,
                "Owner": case.owner,
                "Desk": case.desk,
                "Findings": len(case.assessment.findings),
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
    st.html(f"<style>{Path(__file__).with_suffix('.css').read_text(encoding='utf-8')}</style>")
    with st.sidebar:
        st.html(
            '<div class="desk-brand"><span class="desk-brand-mark" aria-hidden="true">ST</span>'
            "<div><strong>Supply &amp; Trading</strong><small>Agent engineering workshop</small>"
            "</div></div>"
        )
        principal = demo_principal(
            st.selectbox(
                "Demo persona", list(DEMO_IDENTITIES), key="persona", format_func=str.capitalize
            )
        )
        st.caption("Persona selection is a teaching aid, not sign-in.")
        st.html(
            '<p class="desk-sidebar-label">The review workflow</p>'
            '<ol class="desk-workflow">'
            "<li><strong>Draft an exception</strong>Trader asks the cargo agent.</li>"
            "<li><strong>Review independently</strong>Reviewer checks and approves.</li>"
            "<li><strong>Record the case</strong>Trader saves the approved exception.</li></ol>"
        )
        configured = True
        try:
            settings = LiveSettings.from_environment()
            st.html(status_badge("LLM configured", "success"))
            with st.expander("Connection details"):
                st.caption(f"Model: {settings.model}")
        except LabError as error:
            configured = False
            st.html(status_badge("LLM setup required", "warning"))
            with st.expander("Connection details"):
                st.caption(f"{error.code}: {error}")
        state_dir = Path(os.environ.get("WORKSHOP_LAB_STATE_DIR", "artifacts"))
        st.button("Refresh saved state", width="stretch")
        with st.expander("Local storage"):
            st.caption(f"SQLite state: {state_dir / 'supply-trading.sqlite'}")
            st.caption("Saved drafts and cases persist across restarts.")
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
            desk = next(
                (role.capitalize() for role in ("crude", "products") if role in principal.roles),
                "No",
            )
            visible_drafts = store.list_drafts(principal)
            pending = sum(draft_status(draft) == "Awaiting review" for draft in visible_drafts)
            approved = sum(draft_status(draft) == "Ready to record" for draft in visible_drafts)
            st.html(
                '<div class="desk-heading"><div><h1>Cargo review</h1>'
                "<p>Compare the nomination. Understand the exceptions. Keep a human in control.</p>"
                f"</div>{status_badge('Synthetic workshop')}</div>"
                '<div class="desk-activity">'
                f"<span><strong>{escape(desk)} desk</strong></span>"
                f"<span><strong>{pending}</strong> awaiting review</span>"
                f"<span><strong>{approved}</strong> ready to record</span>"
                f"<span><strong>{len(store.list_cases(principal))}</strong> recorded cases</span>"
                "</div>"
            )
            cargo_tab, review_tab, cases_tab = st.tabs(
                ["Cargo review", "Review & record", "Cases"], key="navigation", on_change="rerun"
            )
            with cargo_tab:
                cargo_review(lab, principal, configured, session)
            with review_tab:
                review_queue(lab, principal)
            with cases_tab:
                recorded_cases(store, principal)
            st.divider()
            st.caption(
                "Synthetic data | Local SQLite | Microsoft Agent Framework. "
                "Recording an exception is not trade execution or shipping approval."
            )
    except (LabError, ValueError, ValidationError, OSError, sqlite3.Error) as error:
        code = error.code if isinstance(error, LabError) else "INPUT_OR_ENVIRONMENT_ERROR"
        st.error(f"{code}: {error}")


if __name__ == "__main__":
    main()
