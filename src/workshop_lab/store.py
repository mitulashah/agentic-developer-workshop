import hashlib
import json
import sqlite3
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter

from .models import (
    AccessDenied,
    ApprovalExpired,
    ApprovalMismatch,
    ApprovalRequired,
    Assessment,
    ConfigurationError,
    Draft,
    ExceptionCase,
    InvalidPlan,
    Principal,
    SourceChanged,
    ToolTimeout,
)


def payload_fingerprint(payload: dict[str, object]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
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
        "expires_at": draft.expires_at,
    }


def read_assessment(row: sqlite3.Row) -> dict[str, object]:
    values = dict(row)
    values["assessment"] = TypeAdapter(Assessment).validate_json(values.pop("assessment_json"))
    return values


def checked_draft(row: sqlite3.Row) -> Draft:
    draft = Draft(**read_assessment(row))
    if payload_fingerprint(draft_payload(draft)) != draft.fingerprint:
        raise ApprovalMismatch("Draft parameters changed; create and review a new draft.")
    return draft


class Store:
    def __init__(self, path: Path, clock: Callable[[], float] = time.time) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.clock = clock
        self.connection = sqlite3.connect(path, timeout=5, isolation_level=None)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        columns = {
            row["name"] for row in self.connection.execute("PRAGMA table_info(drafts)").fetchall()
        }
        if columns and "assessment_json" not in columns:
            self.connection.close()
            raise ConfigurationError(
                "This is an older workshop database. Use supply-trading.sqlite or a new state "
                "directory; previous state has not been modified."
            )
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS drafts (
                id TEXT PRIMARY KEY,
                owner TEXT NOT NULL,
                desk TEXT NOT NULL,
                session TEXT NOT NULL,
                summary TEXT NOT NULL,
                policy_id TEXT NOT NULL,
                assessment_json TEXT NOT NULL,
                fingerprint TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('PROPOSED', 'APPROVED', 'EXECUTED')),
                expires_at REAL NOT NULL,
                approver TEXT
            );
            CREATE TABLE IF NOT EXISTS exception_cases (
                id TEXT PRIMARY KEY,
                draft_id TEXT NOT NULL UNIQUE REFERENCES drafts(id),
                owner TEXT NOT NULL,
                desk TEXT NOT NULL,
                summary TEXT NOT NULL,
                assessment_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY,
                owner TEXT NOT NULL,
                session TEXT NOT NULL,
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at REAL NOT NULL
            );
        """)

    def close(self) -> None:
        self.connection.close()

    def create_draft(
        self, principal: Principal, session: str, assessment: Assessment, policy_id: str
    ) -> Draft:
        if "requester" not in principal.roles or assessment.desk not in principal.roles:
            raise AccessDenied("This demo identity cannot draft an exception for this desk.")
        if not assessment.findings:
            raise InvalidPlan(
                "No discrepancy was found in the implemented checks; no exception draft."
            )
        if not policy_id.strip():
            raise ValueError("An exception draft needs a policy ID.")
        identifier = "exception-draft-" + uuid.uuid4().hex
        expires_at = self.clock() + 900
        summary = (
            f"{assessment.cargo_id}: {len(assessment.findings)} finding(s) "
            "for Supply & Trading review"
        )
        draft = Draft(
            identifier,
            principal.name,
            assessment.desk,
            session,
            summary,
            policy_id,
            assessment,
            "",
            "PROPOSED",
            expires_at,
            None,
        )
        fingerprint = payload_fingerprint(draft_payload(draft))
        assessment_json = json.dumps(asdict(assessment), sort_keys=True)
        self.connection.execute(
            "INSERT INTO drafts VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PROPOSED', ?, NULL)",
            (
                identifier,
                principal.name,
                assessment.desk,
                session,
                summary,
                policy_id,
                assessment_json,
                fingerprint,
                expires_at,
            ),
        )
        return self.show_draft(identifier, principal)

    def show_draft(self, identifier: str, principal: Principal) -> Draft:
        row = self.connection.execute(
            "SELECT * FROM drafts WHERE id = ?",
            (identifier,),
        ).fetchone()
        if (
            row is None
            or row["desk"] not in principal.roles
            or (row["owner"] != principal.name and "approver" not in principal.roles)
        ):
            raise AccessDenied("Draft not found or not visible to this demo identity.")
        return checked_draft(row)

    def _visible_rows(
        self, table: Literal["drafts", "exception_cases"], principal: Principal
    ) -> list[sqlite3.Row]:
        desks = sorted(principal.roles.intersection({"crude", "products"}))
        if not desks:
            raise AccessDenied("This demo identity cannot view the exception register.")
        placeholders = ",".join("?" for _ in desks)
        return self.connection.execute(
            f"SELECT * FROM {table} WHERE desk IN ({placeholders}) "
            "AND (owner = ? OR ? = 1) ORDER BY rowid DESC",
            (*desks, principal.name, int("approver" in principal.roles)),
        ).fetchall()

    def list_drafts(self, principal: Principal) -> tuple[Draft, ...]:
        return tuple(checked_draft(row) for row in self._visible_rows("drafts", principal))

    def list_cases(self, principal: Principal) -> tuple[ExceptionCase, ...]:
        return tuple(
            ExceptionCase(**read_assessment(row))
            for row in self._visible_rows("exception_cases", principal)
        )

    def approve(self, identifier: str, fingerprint: str, principal: Principal) -> Draft:
        if "approver" not in principal.roles:
            raise AccessDenied("Only a demo approver can approve a draft.")
        draft = self.show_draft(identifier, principal)
        if draft.owner == principal.name:
            raise AccessDenied("A different person must approve the draft.")
        if draft.fingerprint != fingerprint:
            raise ApprovalMismatch("Review the exact draft and use its fingerprint.")
        if draft.status == "EXECUTED":
            raise ApprovalRequired("This draft has already been executed.")
        if self.clock() >= draft.expires_at:
            raise ApprovalExpired("The draft expired; create and review a new draft.")
        self.connection.execute(
            "UPDATE drafts SET status = 'APPROVED', approver = ? "
            "WHERE id = ? AND fingerprint = ? AND status IN ('PROPOSED', 'APPROVED') "
            "AND expires_at > ?",
            (principal.name, identifier, fingerprint, self.clock()),
        )
        approved = self.show_draft(identifier, principal)
        if approved.status != "APPROVED":
            raise ApprovalRequired(
                "Approval did not complete; read the draft state before retrying."
            )
        return approved

    def execute(
        self,
        identifier: str,
        principal: Principal,
        *,
        current_source_hash: Callable[[str], str],
        simulate_lost_response: bool = False,
    ) -> ExceptionCase:
        if "requester" not in principal.roles:
            raise AccessDenied("This demo identity cannot record an exception case.")
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            draft = self.show_draft(identifier, principal)
            if draft.owner != principal.name:
                raise AccessDenied("Only the draft owner can execute it.")
            existing = self.connection.execute(
                "SELECT * FROM exception_cases WHERE draft_id = ?", (identifier,)
            ).fetchone()
            if existing is not None:
                self.connection.commit()
                return ExceptionCase(**read_assessment(existing))
            if draft.status != "APPROVED" or not draft.approver:
                raise ApprovalRequired("The exact draft needs approval before execution.")
            if self.clock() >= draft.expires_at:
                raise ApprovalExpired("The draft expired; create and review a new draft.")
            if current_source_hash(draft.assessment.cargo_id) != draft.assessment.source_hash:
                raise SourceChanged(
                    "Source records or checks changed; reconcile and review a new draft."
                )
            case = ExceptionCase(
                "exception-case-" + uuid.uuid4().hex,
                identifier,
                draft.owner,
                draft.desk,
                draft.summary,
                draft.assessment,
            )
            self.connection.execute(
                "INSERT INTO exception_cases VALUES (?, ?, ?, ?, ?, ?)",
                (
                    case.id,
                    case.draft_id,
                    case.owner,
                    case.desk,
                    case.summary,
                    json.dumps(asdict(case.assessment), sort_keys=True),
                ),
            )
            self.connection.execute(
                "UPDATE drafts SET status = 'EXECUTED' WHERE id = ?", (identifier,)
            )
            self.connection.commit()
        finally:
            if self.connection.in_transaction:
                self.connection.rollback()
        if simulate_lost_response:
            raise ToolTimeout(
                "The response was lost after recording the exception case. "
                "The outcome is uncertain; "
                "retry execute with the SAME draft ID to recover, not a new request."
            )
        return case

    def case_count(self) -> int:
        return int(self.connection.execute("SELECT COUNT(*) FROM exception_cases").fetchone()[0])

    def remember(self, principal: Principal, session: str, question: str, answer: str) -> None:
        now = self.clock()
        self.connection.execute("DELETE FROM messages WHERE created_at <= ?", (now - 3600,))
        self.connection.executemany(
            "INSERT INTO messages(owner, session, role, text, created_at) VALUES (?, ?, ?, ?, ?)",
            [
                (principal.name, session, "user", question, now),
                (principal.name, session, "assistant", answer, now),
            ],
        )

    def history(self, principal: Principal, session: str) -> list[dict[str, str]]:
        rows = self.connection.execute(
            "SELECT role, text FROM messages WHERE owner = ? AND session = ? "
            "AND created_at > ? ORDER BY id DESC LIMIT 4",
            (principal.name, session, self.clock() - 3600),
        ).fetchall()
        return [{"role": row["role"], "text": row["text"]} for row in reversed(rows)]
