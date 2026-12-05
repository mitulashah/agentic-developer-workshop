import hashlib
import json
import sqlite3
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from .models import (
    AccessDenied,
    ApprovalExpired,
    ApprovalMismatch,
    ApprovalRequired,
    Draft,
    Principal,
    Ticket,
    ToolTimeout,
)


def payload_fingerprint(payload: dict[str, str | float]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


class Store:
    def __init__(self, path: Path, clock: Callable[[], float] = time.time) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.clock = clock
        self.connection = sqlite3.connect(path, timeout=5, isolation_level=None)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS drafts (
                id TEXT PRIMARY KEY,
                owner TEXT NOT NULL,
                session TEXT NOT NULL,
                summary TEXT NOT NULL,
                policy_id TEXT NOT NULL,
                fingerprint TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('PROPOSED', 'APPROVED', 'EXECUTED')),
                expires_at REAL NOT NULL,
                approver TEXT
            );
            CREATE TABLE IF NOT EXISTS tickets (
                id TEXT PRIMARY KEY,
                draft_id TEXT NOT NULL UNIQUE REFERENCES drafts(id),
                owner TEXT NOT NULL,
                summary TEXT NOT NULL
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
        self, principal: Principal, session: str, summary: str, policy_id: str
    ) -> Draft:
        if "requester" not in principal.roles:
            raise AccessDenied("This demo identity cannot draft a ticket.")
        if not summary.strip() or len(summary) > 160 or not policy_id.strip():
            raise ValueError("A draft needs a 1-160 character summary and a policy ID.")
        identifier = "draft-" + uuid.uuid4().hex
        expires_at = self.clock() + 900
        payload = {
            "id": identifier,
            "owner": principal.name,
            "session": session,
            "summary": summary,
            "policy_id": policy_id,
            "expires_at": expires_at,
        }
        fingerprint = payload_fingerprint(payload)
        self.connection.execute(
            "INSERT INTO drafts VALUES (?, ?, ?, ?, ?, ?, 'PROPOSED', ?, NULL)",
            (identifier, principal.name, session, summary, policy_id, fingerprint, expires_at),
        )
        return self.show_draft(identifier, principal)

    def show_draft(self, identifier: str, principal: Principal) -> Draft:
        row = self.connection.execute(
            "SELECT * FROM drafts WHERE id = ? AND (owner = ? OR ? = 1)",
            (identifier, principal.name, int("approver" in principal.roles)),
        ).fetchone()
        if row is None:
            raise AccessDenied("Draft not found or not visible to this demo identity.")
        draft = Draft(**dict(row))
        fingerprint = payload_fingerprint(
            {
                "id": draft.id,
                "owner": draft.owner,
                "session": draft.session,
                "summary": draft.summary,
                "policy_id": draft.policy_id,
                "expires_at": draft.expires_at,
            }
        )
        if fingerprint != draft.fingerprint:
            raise ApprovalMismatch("Draft parameters changed; create and review a new draft.")
        return draft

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
        self, identifier: str, principal: Principal, *, simulate_lost_response: bool = False
    ) -> Ticket:
        if "requester" not in principal.roles:
            raise AccessDenied("This demo identity cannot create a simulated ticket.")
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            draft = self.show_draft(identifier, principal)
            if draft.owner != principal.name:
                raise AccessDenied("Only the draft owner can execute it.")
            existing = self.connection.execute(
                "SELECT * FROM tickets WHERE draft_id = ?", (identifier,)
            ).fetchone()
            if existing is not None:
                self.connection.commit()
                return Ticket(**dict(existing))
            if draft.status != "APPROVED" or not draft.approver:
                raise ApprovalRequired("The exact draft needs approval before execution.")
            if self.clock() >= draft.expires_at:
                raise ApprovalExpired("The draft expired; create and review a new draft.")
            ticket = Ticket("ticket-" + uuid.uuid4().hex, identifier, draft.owner, draft.summary)
            self.connection.execute(
                "INSERT INTO tickets VALUES (?, ?, ?, ?)",
                (ticket.id, ticket.draft_id, ticket.owner, ticket.summary),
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
                "The response was lost after commit. The outcome is uncertain to the caller; "
                "retry execute with the SAME draft ID to recover, not a new request."
            )
        return ticket

    def ticket_count(self) -> int:
        return int(self.connection.execute("SELECT COUNT(*) FROM tickets").fetchone()[0])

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
