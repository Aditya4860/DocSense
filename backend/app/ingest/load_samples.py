"""Ingest the bundled sample PDFs: `uv run python -m app.ingest.load_samples`."""

import logging

from sqlmodel import Session, col, select

from app.config import get_settings
from app.db import get_engine, init_db
from app.ingest.indexer import ingest_document
from app.models import Document
from app.vector_store import close_qdrant

logger = logging.getLogger(__name__)


def register_new_samples(session: Session) -> list[str]:
    """Add a row for each sample PDF not loaded yet; return the new document ids."""
    loaded = set(session.exec(select(Document.name).where(col(Document.is_sample))).all())
    new_documents = [
        Document(
            name=path.name, file_path=str(path), size_bytes=path.stat().st_size, is_sample=True
        )
        for path in sorted(get_settings().samples_dir.glob("*.pdf"))
        if path.name not in loaded
    ]
    session.add_all(new_documents)
    session.commit()
    return [document.id for document in new_documents]


def load_samples() -> list[Document]:
    init_db()
    with Session(get_engine()) as session:
        new_ids = register_new_samples(session)
    for document_id in new_ids:
        ingest_document(document_id)
    with Session(get_engine()) as session:
        return list(session.exec(select(Document).where(col(Document.id).in_(new_ids))).all())


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        documents = load_samples()
    finally:
        close_qdrant()
    if not documents:
        print("All sample PDFs are already loaded.")
    for document in documents:
        print(
            f"{document.status:<10} {document.name}: {document.page_count} pages, "
            f"{document.chunk_count} chunks {document.error or ''}"
        )


if __name__ == "__main__":
    main()
