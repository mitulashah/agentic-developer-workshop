import hashlib
import json
import sqlite3
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter

from .domain import Nomination, PositionSnapshot, prepare_change
from .models import (
    AccessDenied,
    ApprovalExpired,
    ApprovalMismatch,
    ApprovalRequired,
    Assessment,
    ConfigurationError,
    Draft,
    NominationChange,
    Principal,
    SourceChanged,
    Submission,
    ToolTimeout,
)


def payload_fingerprint(payload: dict[str, object]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def draft_payload(draft: Draft) -> dict[str, object]:
    return {
        "id": draft.id,
        "owner": draft.owner,
        "desk": draft.desk,
        "session": draft.session,
        "summary": draft.summary,
        "policy_id": draft.policy_id,
        "assessment": asdict(draft.assessment),
        "payload": asdict(draft.payload),
        "expires_at": draft.expires_at,
    }


def checked_draft(row: sqlite3.Row) -> Draft:
    values = dict(row)
    values["assessment"] = TypeAdapter(Assessment).validate_json(values.pop("assessment_json"))
    values["payload"] = TypeAdapter(NominationChange).validate_json(values.pop("payload_json"))
    draft = Draft(**values)
    if payload_fingerprint(draft_payload(draft)) != draft.fingerprint:
        raise ApprovalMismatch("Prepared nomination changed; review a new proposal.")
    return draft


def read_submission(row: sqlite3.Row) -> Submission:
    values = dict(row)
    values["payload"] = TypeAdapter(NominationChange).validate_json(values.pop("payload_json"))
    return Submission(**values)


class Store:
    def __init__(self, path: Path, clock: Callable[[], float] = time.time) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.clock = clock
        self.connection = sqlite3.connect(path, timeout=5, isolation_level=None)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        old = self.connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name IN ('drafts','exception_cases')"
        ).fetchone()
        if old:
            self.connection.close()
            raise ConfigurationError(
                "This is an older cargo/service-desk database. Use position.sqlite or a new "
                "state directory. Previous state has not been modified."
            )
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS position_drafts (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, desk TEXT NOT NULL,
                session TEXT NOT NULL, summary TEXT NOT NULL, policy_id TEXT NOT NULL,
                assessment_json TEXT NOT NULL, payload_json TEXT NOT NULL,
                fingerprint TEXT NOT NULL, status TEXT NOT NULL
                  CHECK(status IN ('PROPOSED','APPROVED','SUBMITTED','REJECTED','SUPERSEDED')),
                expires_at REAL NOT NULL, approver TEXT, decision_reason TEXT
            );
            CREATE TABLE IF NOT EXISTS submissions (
                id TEXT PRIMARY KEY, draft_id TEXT NOT NULL UNIQUE REFERENCES position_drafts(id),
                owner TEXT NOT NULL, desk TEXT NOT NULL, authorized_by TEXT NOT NULL,
                fingerprint TEXT NOT NULL, submitted_at TEXT NOT NULL, gateway TEXT NOT NULL,
                nomination_version TEXT NOT NULL, payload_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS nomination_state (
                position_id TEXT PRIMARY KEY, baseline_version TEXT NOT NULL,
                nomination_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS demo_clock (
                id INTEGER PRIMARY KEY CHECK(id=1), simulated_start TEXT NOT NULL,
                wall_start REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS monitor_state (
                owner TEXT NOT NULL, position_id TEXT NOT NULL, signature TEXT NOT NULL,
                PRIMARY KEY(owner, position_id)
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY, owner TEXT NOT NULL, session TEXT NOT NULL,
                role TEXT NOT NULL, text TEXT NOT NULL, created_at REAL NOT NULL
            );
        """)

    def close(self) -> None:
        self.connection.close()

    def demo_now(self, start: datetime) -> datetime:
        self.connection.execute(
            "INSERT OR IGNORE INTO demo_clock VALUES (1, ?, ?)",
            (start.isoformat(), self.clock()),
        )
        row = self.connection.execute("SELECT * FROM demo_clock WHERE id=1").fetchone()
        return datetime.fromisoformat(row["simulated_start"]) + timedelta(
            seconds=max(0, self.clock() - row["wall_start"])
        )

    def effective_snapshot(self, snapshot: PositionSnapshot) -> PositionSnapshot:
        row = self.connection.execute(
            "SELECT * FROM nomination_state WHERE position_id=?", (snapshot.id,)
        ).fetchone()
        if row is None or row["baseline_version"] != snapshot.nomination.version:
            return snapshot
        nomination = Nomination.model_validate_json(row["nomination_json"])
        return snapshot.model_copy(update={"nomination": nomination})

    def _insert_draft(
        self,
        principal: Principal,
        session: str,
        assessment: Assessment,
        payload: NominationChange,
    ) -> Draft:
        if "requester" not in principal.roles or assessment.desk not in principal.roles:
            raise AccessDenied("This identity cannot prepare an action for this desk.")
        if payload != prepare_change(assessment, Decimal(payload.delivery_to)):
            raise ApprovalMismatch(
                "The nomination payload does not match the deterministic proposal."
            )
        now = self.demo_now(datetime.fromisoformat(assessment.assessed_at))
        remaining = (datetime.fromisoformat(assessment.deadline) - now).total_seconds()
        if remaining <= 0:
            raise ApprovalExpired("The nomination deadline has passed.")
        draft = Draft(
            "nomination-draft-" + uuid.uuid4().hex,
            principal.name,
            assessment.desk,
            session,
            f"Revise {payload.delivery_point} delivery from {payload.delivery_from} to "
            f"{payload.delivery_to} MMBtu and nominate {payload.storage_to} MMBtu to storage.",
            assessment.inputs.policy_id,
            assessment,
            payload,
            "",
            "PROPOSED",
            self.clock() + min(900, remaining),
            None,
            None,
        )
        fingerprint = payload_fingerprint(draft_payload(draft))
        self.connection.execute(
            "INSERT INTO position_drafts VALUES (?,?,?,?,?,?,?,?,?,'PROPOSED',?,NULL,NULL)",
            (
                draft.id,
                draft.owner,
                draft.desk,
                draft.session,
                draft.summary,
                draft.policy_id,
                json.dumps(asdict(assessment), sort_keys=True),
                json.dumps(asdict(payload), sort_keys=True),
                fingerprint,
                draft.expires_at,
            ),
        )
        return self.show_draft(draft.id, principal)

    def create_draft(
        self,
        principal: Principal,
        session: str,
        assessment: Assessment,
        payload: NominationChange | None = None,
    ) -> Draft:
        return self._insert_draft(
            principal, session, assessment, payload or prepare_change(assessment)
        )

    def show_draft(self, identifier: str, principal: Principal) -> Draft:
        row = self.connection.execute(
            "SELECT * FROM position_drafts WHERE id=?", (identifier,)
        ).fetchone()
        if (
            row is None
            or row["desk"] not in principal.roles
            or (row["owner"] != principal.name and "authorizer" not in principal.roles)
        ):
            raise AccessDenied("Proposal not found or not visible to this identity.")
        return checked_draft(row)

    def _visible_rows(
        self, table: Literal["position_drafts", "submissions"], principal: Principal
    ) -> list[sqlite3.Row]:
        desks = sorted(principal.roles.intersection({"gulf_gas", "north_gas"}))
        if not desks:
            raise AccessDenied("This identity cannot view the position desk.")
        placeholders = ",".join("?" for _ in desks)
        return self.connection.execute(
            f"SELECT * FROM {table} WHERE desk IN ({placeholders}) "
            "AND (owner=? OR ?=1) ORDER BY rowid DESC",
            (*desks, principal.name, int("authorizer" in principal.roles)),
        ).fetchall()

    def list_drafts(self, principal: Principal) -> tuple[Draft, ...]:
        return tuple(checked_draft(row) for row in self._visible_rows("position_drafts", principal))

    def list_submissions(self, principal: Principal) -> tuple[Submission, ...]:
        return tuple(read_submission(row) for row in self._visible_rows("submissions", principal))

    def _decision_draft(self, identifier: str, fingerprint: str, principal: Principal) -> Draft:
        if "authorizer" not in principal.roles:
            raise AccessDenied("A named demo scheduler or trader must authorize this action.")
        draft = self.show_draft(identifier, principal)
        if fingerprint != draft.fingerprint:
            raise ApprovalMismatch("Review the exact payload and supply its fingerprint.")
        if draft.status not in {"PROPOSED", "APPROVED"}:
            raise ApprovalRequired(
                f"This proposal is {draft.status.lower()}; it cannot be authorized."
            )
        if self.clock() >= draft.expires_at:
            raise ApprovalExpired("The proposal expired; reconcile and review a fresh action.")
        return draft

    def approve(self, identifier: str, fingerprint: str, principal: Principal) -> Draft:
        self._decision_draft(identifier, fingerprint, principal)
        self.connection.execute(
            "UPDATE position_drafts SET status='APPROVED', approver=? "
            "WHERE id=? AND fingerprint=? AND status IN ('PROPOSED','APPROVED') AND expires_at>?",
            (principal.name, identifier, fingerprint, self.clock()),
        )
        draft = self.show_draft(identifier, principal)
        if draft.status != "APPROVED" or draft.approver != principal.name:
            raise ApprovalRequired("Authorization did not complete; inspect the proposal state.")
        return draft

    def reject(self, identifier: str, fingerprint: str, principal: Principal, reason: str) -> Draft:
        self._decision_draft(identifier, fingerprint, principal)
        if not reason.strip() or len(reason) > 500:
            raise ValueError("A rejection requires a reason of 1-500 characters.")
        cursor = self.connection.execute(
            "UPDATE position_drafts SET status='REJECTED', approver=?, decision_reason=? "
            "WHERE id=? AND fingerprint=? AND status IN ('PROPOSED','APPROVED')",
            (principal.name, reason, identifier, fingerprint),
        )
        if cursor.rowcount != 1:
            raise ApprovalRequired("The proposal changed before rejection; inspect its state.")
        return self.show_draft(identifier, principal)

    def modify(
        self,
        identifier: str,
        fingerprint: str,
        principal: Principal,
        assessment: Assessment,
        delivery_quantity: Decimal,
    ) -> Draft:
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            old = self.show_draft(identifier, principal)
            if old.fingerprint != fingerprint:
                raise ApprovalMismatch("Review the exact proposal before modifying it.")
            if old.status not in {"PROPOSED", "APPROVED"}:
                raise ApprovalRequired("Only an unsubmitted proposal can be replaced.")
            if old.assessment.source_hash != assessment.source_hash:
                raise SourceChanged(
                    "Source evidence changed; request a fresh agent recommendation."
                )
            new = self._insert_draft(
                principal, old.session, assessment, prepare_change(assessment, delivery_quantity)
            )
            self.connection.execute(
                "UPDATE position_drafts SET status='SUPERSEDED', decision_reason=? WHERE id=?",
                (f"Replaced by {new.id}", old.id),
            )
            self.connection.commit()
            return new
        finally:
            if self.connection.in_transaction:
                self.connection.rollback()

    def execute(
        self,
        identifier: str,
        principal: Principal,
        *,
        current_assessment: Callable[[str], Assessment],
        simulate_lost_response: bool = False,
    ) -> Submission:
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            draft = self.show_draft(identifier, principal)
            existing = self.connection.execute(
                "SELECT * FROM submissions WHERE draft_id=?", (identifier,)
            ).fetchone()
            if existing is not None:
                self.connection.commit()
                return read_submission(existing)
            if "authorizer" not in principal.roles:
                raise AccessDenied("This identity cannot commit a nomination.")
            if draft.status != "APPROVED" or draft.approver != principal.name:
                raise ApprovalRequired("The exact action needs this named human's authorization.")
            if self.clock() >= draft.expires_at:
                raise ApprovalExpired("Authorization expired; prepare and review a new action.")
            current = current_assessment(draft.assessment.position_id)
            if current.source_hash != draft.assessment.source_hash:
                raise SourceChanged(
                    "Operational evidence or nomination version changed; re-review."
                )
            expected = prepare_change(current, Decimal(draft.payload.delivery_to))
            if expected != draft.payload:
                raise ApprovalMismatch(
                    "The authorized nomination no longer matches the valid action."
                )
            submitted_at = current.assessed_at
            version = "mock-" + uuid.uuid4().hex[:12]
            nomination = {
                "id": current.inputs.nomination_id,
                "version": version,
                "observed_at": submitted_at,
                "delivery_point": draft.payload.delivery_point,
                "storage_point": draft.payload.storage_point,
                "delivery_quantity": draft.payload.delivery_to,
                "storage_quantity": draft.payload.storage_to,
                "deadline": current.deadline,
                "notes": "Both legs atomically accepted by the simulated scheduling gateway.",
            }
            baseline = self.connection.execute(
                "SELECT baseline_version FROM nomination_state WHERE position_id=?",
                (current.position_id,),
            ).fetchone()
            # A gateway-generated version retains its fixture baseline until a new source revision.
            baseline_version = (
                baseline["baseline_version"]
                if baseline is not None and draft.payload.expected_version.startswith("mock-")
                else draft.payload.expected_version
            )
            self.connection.execute(
                "INSERT INTO nomination_state VALUES (?,?,?) ON CONFLICT(position_id) "
                "DO UPDATE SET baseline_version=excluded.baseline_version, "
                "nomination_json=excluded.nomination_json",
                (current.position_id, baseline_version, json.dumps(nomination, sort_keys=True)),
            )
            receipt = Submission(
                "mock-submission-" + uuid.uuid4().hex,
                draft.id,
                draft.owner,
                draft.desk,
                principal.name,
                draft.fingerprint,
                submitted_at,
                "mock-scheduling-gateway",
                version,
                draft.payload,
            )
            self.connection.execute(
                "INSERT INTO submissions VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    receipt.id,
                    receipt.draft_id,
                    receipt.owner,
                    receipt.desk,
                    receipt.authorized_by,
                    receipt.fingerprint,
                    receipt.submitted_at,
                    receipt.gateway,
                    receipt.nomination_version,
                    json.dumps(asdict(receipt.payload), sort_keys=True),
                ),
            )
            self.connection.execute(
                "UPDATE position_drafts SET status='SUBMITTED' WHERE id=?", (identifier,)
            )
            self.connection.commit()
        finally:
            if self.connection.in_transaction:
                self.connection.rollback()
        if simulate_lost_response:
            raise ToolTimeout(
                "The gateway committed both nomination legs but its response was lost. "
                "Retry execute with the SAME draft ID to recover its receipt; do not redraft."
            )
        return receipt

    def submission_count(self) -> int:
        return int(self.connection.execute("SELECT COUNT(*) FROM submissions").fetchone()[0])

    def monitor_signature(self, principal: Principal, position_id: str) -> str | None:
        row = self.connection.execute(
            "SELECT signature FROM monitor_state WHERE owner=? AND position_id=?",
            (principal.name, position_id),
        ).fetchone()
        return row["signature"] if row else None

    def remember_monitor(self, principal: Principal, position_id: str, signature: str) -> None:
        self.connection.execute(
            "INSERT INTO monitor_state VALUES (?,?,?) ON CONFLICT(owner,position_id) "
            "DO UPDATE SET signature=excluded.signature",
            (principal.name, position_id, signature),
        )

    def remember(self, principal: Principal, session: str, question: str, answer: str) -> None:
        now = self.clock()
        self.connection.execute("DELETE FROM messages WHERE created_at<=?", (now - 3600,))
        self.connection.executemany(
            "INSERT INTO messages(owner,session,role,text,created_at) VALUES (?,?,?,?,?)",
            [
                (principal.name, session, "user", question, now),
                (principal.name, session, "assistant", answer, now),
            ],
        )

    def history(self, principal: Principal, session: str) -> list[dict[str, str]]:
        rows = self.connection.execute(
            "SELECT role,text FROM messages WHERE owner=? AND session=? AND created_at>? "
            "ORDER BY id DESC LIMIT 12",
            (principal.name, session, self.clock() - 3600),
        ).fetchall()
        return [{"role": row["role"], "text": row["text"]} for row in reversed(rows)]
