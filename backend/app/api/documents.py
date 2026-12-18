"""Upload, list, serve and delete PDFs. Ingestion runs as a background task."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlmodel import Session, col, select

from app.config import get_settings
from app.db import get_session
from app.ingest.indexer import ingest_document, remove_document
from app.models import Document, DocumentStatus, UtcDatetime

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
    size_bytes: int
    is_sample: bool
    created_at: UtcDatetime


async def read_pdf(upload: UploadFile, max_bytes: int) -> bytes:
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
    return content


def store_upload(session: Session, name: str, content: bytes) -> Document:
    uploads = get_settings().uploads_dir
    uploads.mkdir(parents=True, exist_ok=True)
    document = Document(name=Path(name).name, file_path="", size_bytes=len(content))
    path = uploads / f"{document.id}.pdf"
    path.write_bytes(content)
    document.file_path = str(path)
    session.add(document)
    return document


def require_editable_library() -> None:
    if get_settings().demo_mode:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "The public demo is limited to the sample documents."
        )


EditableLibrary = Depends(require_editable_library)


def get_document_or_404(session: Session, document_id: str) -> Document:
    document = session.get(Document, document_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    return document


@router.post("", status_code=status.HTTP_202_ACCEPTED, dependencies=[EditableLibrary])
async def upload_documents(
    files: list[UploadFile], background: BackgroundTasks, session: SessionDep
) -> list[DocumentOut]:
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    contents = [
        (upload.filename or "upload.pdf", await read_pdf(upload, max_bytes)) for upload in files
    ]
    documents = [store_upload(session, name, content) for name, content in contents]
    session.commit()
    for document in documents:
        session.refresh(document)
        background.add_task(ingest_document, document.id)
    return [DocumentOut.model_validate(document, from_attributes=True) for document in documents]


@router.get("")
def list_documents(session: SessionDep) -> list[DocumentOut]:
    documents = session.exec(select(Document).order_by(col(Document.created_at).desc())).all()
    return [DocumentOut.model_validate(document, from_attributes=True) for document in documents]


@router.get("/{document_id}/file")
def document_file(document_id: str, session: SessionDep) -> FileResponse:
    document = get_document_or_404(session, document_id)
    return FileResponse(
        document.file_path,
        media_type="application/pdf",
        filename=document.name,
        content_disposition_type="inline",
    )


@router.delete(
    "/{document_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[EditableLibrary]
)
def delete_document(document_id: str, session: SessionDep) -> None:
    document = get_document_or_404(session, document_id)
    if document.status in {DocumentStatus.QUEUED, DocumentStatus.PROCESSING}:
        raise HTTPException(status.HTTP_409_CONFLICT, "Wait until processing finishes.")
    remove_document(session, document)
