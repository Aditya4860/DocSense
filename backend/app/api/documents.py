"""Upload, list, serve and delete PDFs. Ingestion runs as a background task.

In demo mode the shared documents are read-only and each visitor uploads into a private space
(app/visitors.py), within VISITOR_MAX_DOCUMENTS, MAX_UPLOAD_PAGES and UPLOAD_RATE_LIMIT.
"""

from pathlib import Path
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlmodel import Session, col, func, select

from app.config import get_settings
from app.db import get_session
from app.ingest.indexer import ingest_document, remove_document
from app.ingest.parser import PdfError, count_pages
from app.models import Document, DocumentStatus, UtcDatetime
from app.rate_limit import limit_uploads
from app.visitors import Visitor, expires_at, owns, visible_documents

router = APIRouter(prefix="/documents", tags=["documents"])

SessionDep = Annotated[Session, Depends(get_session)]
PDF_MAGIC = b"%PDF-"


class DocumentOut(BaseModel):
    id: str
    name: str
    status: DocumentStatus
    error: str | None
    page_count: int
    chunk_count: int
    progress: float
    size_bytes: int
    is_sample: bool
    created_at: UtcDatetime
    # When a visitor's own upload is deleted (demo mode); None for shared documents.
    expires_at: UtcDatetime | None


def document_out(document: Document) -> DocumentOut:
    return DocumentOut(**document.model_dump(), expires_at=expires_at(document))


def check_page_count(name: str, content: bytes, max_pages: int) -> None:
    if not max_pages:
        return
    try:
        pages = count_pages(content)
    except PdfError as exc:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"{name} is not a valid PDF."
        ) from exc
    if pages > max_pages:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"{name} has {pages} pages; the limit is {max_pages}.",
        )


async def read_pdf(upload: UploadFile, max_bytes: int, max_pages: int) -> bytes:
    name = upload.filename or "upload"
    if not name.lower().endswith(".pdf"):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"{name} is not a PDF.")
    content = await upload.read(max_bytes + 1)
    if len(content) > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE, f"{name} is larger than {limit_mb} MB."
        )
    if not content.startswith(PDF_MAGIC):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"{name} is not a valid PDF.")
    check_page_count(name, content, max_pages)
    return content


def require_upload_space(visitor: str | None) -> None:
    """Demo mode: uploads need a visitor to belong to, and may be turned off."""
    settings = get_settings()
    if not settings.demo_mode:
        return
    if settings.visitor_max_documents == 0:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Uploads are turned off on this demo.")
    if visitor is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Uploads on this demo need an X-Visitor-Id header."
        )


def require_room(session: Session, visitor: str | None, adding: int) -> None:
    """Demo mode: a visitor keeps at most VISITOR_MAX_DOCUMENTS uploads at a time."""
    settings = get_settings()
    if not settings.demo_mode:
        return
    kept = session.exec(
        select(func.count()).select_from(Document).where(col(Document.visitor) == visitor)
    ).one()
    limit = settings.visitor_max_documents
    if kept + adding > limit:
        uploads = "upload" if limit == 1 else "uploads"
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"You can keep {limit} {uploads} here at a time. Delete one to add another.",
        )


def store_upload(session: Session, name: str, content: bytes, visitor: str | None) -> Document:
    uploads = get_settings().uploads_dir
    uploads.mkdir(parents=True, exist_ok=True)
    document = Document(
        name=Path(name).name, file_path="", size_bytes=len(content), visitor=visitor
    )
    path = uploads / f"{document.id}.pdf"
    path.write_bytes(content)
    document.file_path = str(path)
    session.add(document)
    return document


def get_document_or_404(session: Session, document_id: str) -> Document:
    document = session.get(Document, document_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    return document


@router.post("", status_code=status.HTTP_202_ACCEPTED)
@limit_uploads
async def upload_documents(
    request: Request,
    files: list[UploadFile],
    background: BackgroundTasks,
    session: SessionDep,
    visitor: Visitor,
) -> list[DocumentOut]:
    settings = get_settings()
    require_upload_space(visitor)
    max_bytes, max_pages = settings.max_upload_mb * 1024 * 1024, settings.max_upload_pages
    contents = [
        (upload.filename or "upload.pdf", await read_pdf(upload, max_bytes, max_pages))
        for upload in files
    ]
    # No await from the count to the commit, so concurrent uploads cannot both pass it.
    require_room(session, visitor, len(contents))
    documents = [store_upload(session, name, content, visitor) for name, content in contents]
    session.commit()
    for document in documents:
        session.refresh(document)
        background.add_task(ingest_document, document.id)
    return [document_out(document) for document in documents]


@router.get("")
def list_documents(session: SessionDep, visitor: Visitor) -> list[DocumentOut]:
    documents = session.exec(
        select(Document).where(visible_documents(visitor)).order_by(col(Document.created_at).desc())
    ).all()
    return [document_out(document) for document in documents]


@router.get("/{document_id}/file")
def document_file(document_id: str, session: SessionDep) -> FileResponse:
    document = get_document_or_404(session, document_id)
    return FileResponse(
        document.file_path,
        media_type="application/pdf",
        filename=document.name,
        content_disposition_type="inline",
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: str, session: SessionDep, visitor: Visitor) -> None:
    document = get_document_or_404(session, document_id)
    if get_settings().demo_mode and document.visitor is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Shared documents can't be deleted on the public demo."
        )
    if not owns(visitor, document):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    if document.status in {DocumentStatus.QUEUED, DocumentStatus.PROCESSING}:
        raise HTTPException(status.HTTP_409_CONFLICT, "Wait until processing finishes.")
    remove_document(session, document)
