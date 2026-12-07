import asyncio
import os
import sqlite3
import sys
import time
import uuid
from contextlib import closing
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import streamlit as st
from pydantic import ValidationError

from workshop_lab.domain import PositionBook, parse_delivery_quantity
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
    demo_principal,
)
from workshop_lab.store import Store
from workshop_lab.telemetry import Telemetry


def launch(state_dir: Path, port: int, book: Path | None = None) -> int:
    from streamlit.web import cli

    os.environ["WORKSHOP_LAB_STATE_DIR"] = str(state_dir.resolve())
    if book:
        os.environ["WORKSHOP_LAB_BOOK"] = str(book.resolve())
    else:
        os.environ.pop("WORKSHOP_LAB_BOOK", None)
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


def draft_status(draft: Draft) -> str:
    if draft.status in {"PROPOSED", "APPROVED"} and time.time() >= draft.expires_at:
        return "Expired"
    return {
        "PROPOSED": "Awaiting authorization",
        "APPROVED": "Authorized / pending submission",
        "SUBMITTED": "Submitted to mock gateway",
        "REJECTED": "Rejected",
        "SUPERSEDED": "Replaced",
    }.get(draft.status, draft.status)


def central_time(timestamp: str) -> str:
    return (
        datetime.fromisoformat(timestamp)
        .astimezone(ZoneInfo("America/Chicago"))
        .strftime("%d %b %Y, %I:%M %p %Z")
    )


def position_review(lab: Lab, principal: Principal, configured: bool, session: str) -> None:
    positions = [
        item.id for item in lab.knowledge.book.data.positions if item.desk in principal.roles
    ]
    if not positions:
        st.info("This demo persona has no physical-position access.")
        return
    identifier = st.selectbox("Position", positions, key=f"position:{principal.name}")
    assessment = lab.assess(identifier, principal)
    snapshot = lab.snapshot(identifier, principal)
    st.subheader(f"{snapshot.nomination.delivery_point} | Gas day {snapshot.gas_day}")
    st.caption(
        f"Simulated clock: {central_time(assessment.assessed_at)}. "
        f"Deadline: {central_time(assessment.deadline)}. "
        "All operational systems and cost assumptions below are synthetic."
    )
    st.dataframe(
        [
            {"Measure": "Booked net supply", "MMBtu": assessment.inputs.net_supply},
            {"Measure": "Latest demand forecast", "MMBtu": assessment.inputs.demand},
            {"Measure": "Delivery nomination", "MMBtu": assessment.inputs.delivery_quantity},
            {"Measure": "Nominated storage injection", "MMBtu": assessment.inputs.storage_quantity},
            {"Measure": "Unallocated physical position", "MMBtu": assessment.physical_imbalance},
            {
                "Measure": "Commodity long (including planned storage)",
                "MMBtu": assessment.commodity_long,
            },
        ],
        hide_index=True,
        width="stretch",
    )
    st.caption("Storage nominations allocate future gas. They do not move physical inventory now.")
    st.subheader("Evidence and cause")
    st.write("Root causes: " + (", ".join(assessment.root_causes) or "No intervention required."))
    st.dataframe(
        [
            {
                "System": type(feed).__name__,
                "Source": feed.id,
                "Version": feed.version,
                "Observed": feed.observed_at.isoformat(),
            }
            for feed in snapshot.feeds()
        ],
        hide_index=True,
        width="stretch",
    )
    if assessment.findings:
        st.dataframe(
            [asdict(item) for item in assessment.findings], hide_index=True, width="stretch"
        )
    with st.expander("Synthetic source records"):
        st.json(snapshot.model_dump(mode="json"))
    st.subheader("Alternatives")
    if assessment.alternatives:
        st.dataframe(
            [
                {
                    "Option": item.label,
                    "Executable": item.eligible,
                    "Estimated cost USD": item.estimated_cost_usd,
                    "Expected physical imbalance MMBtu": item.expected_physical_imbalance,
                    "Constraints": "; ".join(item.blockers),
                    "Explanation": item.explanation,
                }
                for item in assessment.alternatives
            ],
            hide_index=True,
            width="stretch",
        )
    else:
        st.info("No nomination change is needed in the implemented checks.")
    with st.container(border=True, key="agent_panel"):
        st.subheader("Position exception agent")
        if not configured:
            st.warning("Set LLM_ENDPOINT, LLM_MODEL and LLM_API_KEY in .env to use the agent.")
        with st.form(f"agent:{principal.name}:{identifier}"):
            question = st.text_area(
                "Review question",
                value="Investigate the cause and compare the available actions.",
                max_chars=850,
            )
            prepare = st.form_submit_button(
                "Prepare action", disabled=not configured, type="primary"
            )
            investigate = st.form_submit_button("Investigate position", disabled=not configured)
        result_key = f"result:{principal.name}:{identifier}"
        if prepare or investigate:
            st.session_state.pop(result_key, None)
            action = "Prepare an action" if prepare else "Investigate"
            with st.spinner("Gathering evidence and asking the LLM for a recommendation..."):
                st.session_state[result_key] = asyncio.run(
                    lab.run(
                        Request(
                            principal,
                            session,
                            f"{action} for {identifier}. {question}",
                        )
                    )
                )
        result: RunResult | None = st.session_state.get(result_key)
        if result:
            st.text(result.answer)
            st.caption(f"Status: {result.status}. Sources: {', '.join(result.citations)}")
            if result.error:
                st.error(f"{result.error}: no nomination was submitted.")
            if result.draft:
                st.info(
                    "Prepared nomination saved. Open Human approval to authorize, "
                    "reject or modify it."
                )
                st.code(result.draft.id, language=None)
    st.caption(
        "Continuous monitoring: python -m workshop_lab monitor --interval 10. "
        "Only changed evidence triggers another LLM recommendation; it never submits autonomously."
    )


def review_queue(lab: Lab, principal: Principal) -> None:
    drafts = lab.store.list_drafts(principal)
    st.subheader("Human approval")
    if not drafts:
        st.info("No prepared actions. Investigate a position and choose Prepare action first.")
        return
    st.dataframe(
        [
            {
                "Position": item.assessment.position_id,
                "Requester": item.owner,
                "Status": draft_status(item),
                "Authorized by": item.approver or "",
            }
            for item in drafts
        ],
        hide_index=True,
        width="stretch",
    )
    by_id = {draft.id: draft for draft in drafts}
    pending = st.session_state.pop(f"select_draft:{principal.name}", None)
    if pending in by_id:
        st.session_state[f"draft:{principal.name}"] = pending
    identifier = st.selectbox(
        "Prepared action",
        list(by_id),
        key=f"draft:{principal.name}",
        format_func=lambda key: (
            f"{by_id[key].assessment.position_id} | {by_id[key].owner} | {key[-8:]}"
        ),
    )
    draft = by_id[identifier]
    st.write(draft.summary)
    st.dataframe(
        [
            {
                "Nomination leg": draft.payload.delivery_point,
                "From MMBtu": draft.payload.delivery_from,
                "To MMBtu": draft.payload.delivery_to,
            },
            {
                "Nomination leg": draft.payload.storage_point,
                "From MMBtu": draft.payload.storage_from,
                "To MMBtu": draft.payload.storage_to,
            },
        ],
        hide_index=True,
        width="stretch",
    )
    st.write(
        f"Expected unallocated position: {draft.payload.residual_physical_imbalance} MMBtu. "
        f"Remaining commodity long: {draft.payload.remaining_commodity_long} MMBtu. "
        f"Estimated storage/routing/remaining imbalance cost: ${draft.payload.estimated_cost_usd} "
        "(invented assumptions)."
    )
    st.caption(
        f"Deadline: {central_time(draft.assessment.deadline)}. Expected nomination version: "
        f"{draft.payload.expected_version}. Status: {draft_status(draft)}."
    )
    if draft.decision_reason:
        st.info(draft.decision_reason)
    with st.expander("Exact prepared payload, evidence and fingerprint"):
        st.json(asdict(draft))
    expired = time.time() >= draft.expires_at
    actionable = draft.status in {"PROPOSED", "APPROVED"} and not expired
    authorized = "authorizer" in principal.roles
    reviewed = st.checkbox(
        "I reviewed both nomination legs, exposure, deadline and the exact payload.",
        key=f"reviewed:{principal.name}:{draft.id}:{draft.fingerprint}",
    )
    if st.button(
        "Approve submission",
        disabled=not (actionable and authorized and reviewed),
        key=f"approve:{principal.name}:{draft.id}:{draft.fingerprint}",
        type="primary",
    ):
        if not actionable or not authorized or not reviewed:
            raise ApprovalRequired("Explicitly review and authorize this exact current action.")
        receipt = lab.authorize_and_submit(draft.id, draft.fingerprint, principal)
        st.session_state[f"notice:{principal.name}"] = (
            f"Mock gateway submitted both legs: {receipt.id}"
        )
        st.rerun()
    reason = st.text_input("Rejection reason", key=f"reason:{principal.name}:{draft.id}")
    if st.button(
        "Reject",
        disabled=not (actionable and authorized and reason.strip()),
        key=f"reject:{principal.name}:{draft.id}:{draft.fingerprint}",
    ):
        if not actionable or not authorized or not reason.strip():
            raise ApprovalRequired("A rejection needs a named authorizer and an explicit reason.")
        lab.store.reject(draft.id, draft.fingerprint, principal, reason)
        st.rerun()
    target = st.text_input(
        "Delivery quantity (MMBtu)",
        value=draft.payload.delivery_to,
        key=f"target:{principal.name}:{draft.id}:{draft.fingerprint}",
    )
    if st.button(
        "Modify proposal",
        disabled=not actionable,
        key=f"modify:{principal.name}:{draft.id}:{draft.fingerprint}",
    ):
        if not actionable:
            raise ApprovalRequired("Only a current unsubmitted proposal can be modified.")
        new = lab.modify(draft.id, draft.fingerprint, principal, parse_delivery_quantity(target))
        st.session_state[f"select_draft:{principal.name}"] = new.id
        st.session_state[f"notice:{principal.name}"] = (
            f"New unapproved proposal {new.id}. Storage is recalculated; review before authorizing."
        )
        st.rerun()
    if draft.status in {"APPROVED", "SUBMITTED"}:
        if st.button("Recover submission", key=f"recover:{principal.name}:{draft.id}"):
            receipt = lab.execute(draft.id, principal)
            st.success(f"Mock submission receipt: {receipt.id}")
    st.caption(
        "Approval submits directly to the simulated gateway after revalidation. "
        "No real ETRM, pipeline, storage movement, trade or money transfer is connected."
    )


def submissions(store: Store, principal: Principal) -> None:
    receipts = store.list_submissions(principal)
    st.subheader("Mock nomination submissions")
    if not receipts:
        st.info("Nothing submitted. Preparing an action alone does not change nominations.")
        return
    st.dataframe(
        [
            {
                "Receipt": item.id,
                "Position": item.payload.position_id,
                "Authorized by": item.authorized_by,
                "Gateway": item.gateway,
                "Nomination version": item.nomination_version,
            }
            for item in receipts
        ],
        hide_index=True,
        width="stretch",
    )
    with st.expander("Durable submission receipts"):
        for receipt in receipts:
            st.json(asdict(receipt), expanded=False)


def main() -> None:
    st.set_page_config(page_title="Supply & Trading Position Exception Agent", layout="wide")
    st.html(f"<style>{Path(__file__).with_suffix('.css').read_text(encoding='utf-8')}</style>")
    state_dir = Path(os.environ.get("WORKSHOP_LAB_STATE_DIR", "artifacts"))
    configured = True
    with st.sidebar:
        st.html(
            '<div class="desk-brand"><span class="desk-brand-mark" aria-hidden="true">ST</span>'
            "<div><strong>Supply &amp; Trading</strong><small>Position exception workshop</small>"
            "</div></div>"
        )
        principal = demo_principal(
            st.selectbox(
                "Demo persona",
                list(DEMO_IDENTITIES),
                key="persona",
                format_func=str.capitalize,
            )
        )
        st.caption(
            "Persona selection is not sign-in. Scheduler and trader can authorize; analyst cannot."
        )
        try:
            settings = LiveSettings.from_environment()
            st.success("LLM configured")
            st.caption(f"Model: {settings.model}")
        except LabError as error:
            configured = False
            st.warning("LLM setup required")
            with st.expander("Connection details"):
                st.caption(f"{error.code}: {error}")
        st.caption(f"SQLite state: {state_dir / 'position.sqlite'}")
        st.button("Refresh saved state")
    st.title("Supply & Trading Position Exception Agent")
    st.caption(
        "Synthetic feeds -> position reconciliation -> proposed nomination -> named-human "
        "authorization -> deterministic mock submission."
    )
    session = st.session_state.setdefault("conversation_session", "ui-" + uuid.uuid4().hex)
    notice = st.session_state.pop(f"notice:{principal.name}", None)
    if notice:
        st.success(notice)
    if not principal.roles:
        st.warning("This demo persona has no desk access.")
        return
    try:
        book_path = os.environ.get("WORKSHOP_LAB_BOOK")
        with (
            closing(Telemetry(state_dir / "traces.jsonl")) as telemetry,
            closing(Store(state_dir / "position.sqlite")) as store,
        ):
            lab = Lab(
                store,
                telemetry,
                Knowledge(PositionBook.load(Path(book_path) if book_path else None)),
            )
            position_tab, approval_tab, submissions_tab = st.tabs(
                ["Positions", "Human approval", "Submissions"],
                key="navigation",
                on_change="rerun",
            )
            with position_tab:
                position_review(lab, principal, configured, session)
            with approval_tab:
                review_queue(lab, principal)
            with submissions_tab:
                submissions(store, principal)
    except (LabError, ValueError, ValidationError, OSError, sqlite3.Error) as error:
        code = error.code if isinstance(error, LabError) else "INPUT_OR_ENVIRONMENT_ERROR"
        st.error(f"{code}: {error}")


if __name__ == "__main__":
    main()
