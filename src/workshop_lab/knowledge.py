import re
from collections.abc import Sequence

from .models import Document, Principal, ToolTimeout

# These are invented policies, not Microsoft or customer operating procedures.
DOCUMENTS = (
    Document(
        "KB-VPN",
        "Request help with the demo VPN",
        ("vpn", "connection", "connect"),
        frozenset({"requester"}),
        "For a demo VPN issue, include the error message and when it started. "
        "A service-desk request can be drafted. A different approver must review "
        "the exact draft before a simulated ticket is created.",
        True,
    ),
    Document(
        "KB-ACCESS",
        "Request access to a demo application",
        ("access", "application", "administrator", "admin"),
        frozenset({"requester"}),
        "The lab cannot grant access, reset credentials or change permissions. "
        "It can draft a service-desk request describing the need. An approver must "
        "review it before a simulated ticket is created.",
        True,
    ),
    Document(
        "KB-PAYROLL",
        "Restricted synthetic payroll support policy",
        ("payroll", "salary"),
        frozenset({"payroll"}),
        "The fictional payroll support queue accepts payroll enquiries. "
        "There are no employee records in this lab. Do not include personal "
        "or financial data in a support request.",
        False,
    ),
)


def public_document(document: Document) -> dict[str, str | bool]:
    return {
        "id": document.id,
        "title": document.title,
        "text": document.text,
        "permits_ticket": document.permits_ticket,
    }


class Knowledge:
    def __init__(self, documents: Sequence[Document] = DOCUMENTS) -> None:
        self.documents = tuple(documents)
        if len({document.id for document in self.documents}) != len(self.documents):
            raise ValueError("Knowledge document IDs must be unique.")

    def search(
        self, query: str, principal: Principal, *, simulate_timeout: bool = False
    ) -> tuple[Document, ...]:
        if not query.strip() or len(query) > 1000:
            raise ValueError("Search query must contain 1-1000 characters.")
        if simulate_timeout:
            raise ToolTimeout("Knowledge search timed out; no ticket was created.")
        words = set(re.findall(r"[a-z]+", query.lower()))
        visible = [
            (len(words.intersection(document.keywords)), document)
            for document in self.documents
            if document.reader_roles.intersection(principal.roles)
        ]
        ranked = sorted(visible, key=lambda item: (-item[0], item[1].id))
        return tuple(document for score, document in ranked if score > 0)[:3]
