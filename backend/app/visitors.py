"""Private spaces for the visitors of the public demo (DEMO_MODE).

Each browser makes a random id, keeps it, and sends it in the X-Visitor-Id header. Uploads and
conversations are stored under a hash of that id, so a visitor sees the shared documents (the
samples) plus their own, and only their own conversations. A document's file is served to
whoever has its id: an unguessable link that is never listed to other visitors.

Outside demo mode there is one shared library and the header is ignored.
"""

import hashlib
import re
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import ColumnElement, or_, true
from sqlmodel import Session, col, select

from app.config import get_settings
from app.models import Conversation, Document

VISITOR_ID_RE = re.compile(r"[A-Za-z0-9_-]{16,128}")


def visitor_key(visitor_id: str | None) -> str | None:
    """The stored form of a visitor id: its hash, so the database never holds the id itself."""
    if visitor_id is None or not get_settings().demo_mode:
        return None
    if not VISITOR_ID_RE.fullmatch(visitor_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "X-Visitor-Id is not a valid id.")
    return hashlib.sha256(visitor_id.encode()).hexdigest()


def current_visitor(x_visitor_id: Annotated[str | None, Header()] = None) -> str | None:
    return visitor_key(x_visitor_id)


Visitor = Annotated[str | None, Depends(current_visitor)]


def visible_documents(visitor: str | None) -> ColumnElement[bool]:
    """Documents a visitor can list and search: the shared ones and their own."""
    if not get_settings().demo_mode:
        return true()
    return or_(col(Document.visitor).is_(None), col(Document.visitor) == visitor)


def own_conversations(visitor: str | None) -> ColumnElement[bool]:
    if not get_settings().demo_mode:
        return true()
    return col(Conversation.visitor) == visitor


def owns(visitor: str | None, row: Document | Conversation) -> bool:
    return not get_settings().demo_mode or row.visitor == visitor


def searchable_documents(
    session: Session, visitor: str | None, requested: Sequence[str] | None
) -> list[str] | None:
    """The documents a question may search: those asked for that the visitor can see.

    None (every document) only outside demo mode; there, the request is passed through.
    """
    if not get_settings().demo_mode:
        return None if requested is None else list(requested)
    visible = list(session.exec(select(Document.id).where(visible_documents(visitor))))
    if requested is None:
        return visible
    allowed = set(visible)
    return [document_id for document_id in requested if document_id in allowed]


def expires_at(document: Document) -> datetime | None:
    """When a visitor's upload is deleted; None for shared documents."""
    if document.visitor is None:
        return None
    return document.created_at + timedelta(minutes=get_settings().visitor_ttl_minutes)
