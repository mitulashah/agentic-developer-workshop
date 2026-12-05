import re
from collections.abc import Sequence

from .domain import CargoBook
from .models import Document, Principal, ToolTimeout

# These are invented policies, not Microsoft or customer operating procedures.
DOCUMENTS = (
    Document(
        "POL-CRUDE-REVIEW",
        "Synthetic crude cargo exception review",
        ("cargo", "crude", "nomination", "contract", "quantity", "loading", "exception"),
        frozenset({"crude"}),
        "Compare the nomination's grade, unit, quantity tolerance and loading date "
        "with its linked synthetic contract. Use the contract's own terms, "
        "not a universal tolerance. A discrepancy may be drafted for an independent reviewer "
        "before recording a local exception "
        "case. This is not a trade, nomination amendment, tolerance waiver or shipping approval. "
        "Terminal comparison is a workshop extension, not an implemented check.",
        True,
    ),
    Document(
        "POL-PRODUCTS-REVIEW",
        "Synthetic refined-products desk review",
        ("cargo", "products", "diesel", "nomination", "contract", "exception"),
        frozenset({"products"}),
        "The fictional products desk follows the same reviewed local exception process. "
        "Its records are not available to the crude desk. No commodity trade or nomination "
        "can be changed by this application.",
        True,
    ),
)


def public_document(document: Document) -> dict[str, str | bool]:
    return {
        "id": document.id,
        "title": document.title,
        "text": document.text,
        "permits_exception": document.permits_exception,
    }


class Knowledge:
    def __init__(
        self, documents: Sequence[Document] = DOCUMENTS, book: CargoBook | None = None
    ) -> None:
        self.policies = tuple(documents)
        self.book = book if book is not None else CargoBook.load()
        if len({document.id for document in self.documents}) != len(self.documents):
            raise ValueError("Knowledge document IDs must be unique.")

    @property
    def documents(self) -> tuple[Document, ...]:
        return self.policies + self.book.source_documents()

    def search(
        self, query: str, principal: Principal, *, simulate_timeout: bool = False
    ) -> tuple[Document, ...]:
        if not query.strip() or len(query) > 1000:
            raise ValueError("Search query must contain 1-1000 characters.")
        if simulate_timeout:
            raise ToolTimeout("Policy retrieval timed out; no exception case was recorded.")
        words = set(re.findall(r"[a-z]+", query.lower()))
        visible = [
            (len(words.intersection(document.keywords)), document)
            for document in self.policies
            if document.reader_roles.intersection(principal.roles)
        ]
        ranked = sorted(visible, key=lambda item: (-item[0], item[1].id))
        return tuple(document for score, document in ranked if score > 0)[:3]
