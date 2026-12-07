from .domain import PositionBook
from .models import Document, Principal, ToolTimeout


def public_document(document: Document) -> dict[str, str | bool]:
    return {
        "id": document.id,
        "title": document.title,
        "text": document.text,
        "permits_exception": document.permits_exception,
    }


class Knowledge:
    def __init__(self, book: PositionBook | None = None) -> None:
        self.book = book if book is not None else PositionBook.load()

    @property
    def documents(self) -> tuple[Document, ...]:
        return self.book.source_documents()

    def search(
        self,
        query: str,
        principal: Principal,
        *,
        simulate_timeout: bool = False,
    ) -> tuple[Document, ...]:
        if not query.strip() or len(query) > 1000:
            raise ValueError("Search query must contain 1-1000 characters.")
        if simulate_timeout:
            raise ToolTimeout("Evidence retrieval timed out; no nomination was submitted.")
        return tuple(
            document
            for document in self.documents
            if document.permits_exception and document.reader_roles.intersection(principal.roles)
        )
