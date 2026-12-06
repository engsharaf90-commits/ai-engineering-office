"""Document management: versioned storage, generation from templates, text access, knowledge ingestion."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from app.core.events import publish
from app.models import Document, DocumentVersion
from app.reports import generator
from app.services.storage import extract_text, storage, store_bytes


def add_version(db: Session, doc: Document, data: bytes, filename: str, created_by: str, note: str = "") -> DocumentVersion:
    key, sha, mime, size = store_bytes(data, filename, prefix=f"documents/{doc.id}")
    doc.current_version += 1
    v = DocumentVersion(document_id=doc.id, version=doc.current_version, storage_key=key, filename=filename,
                        mime_type=mime, size_bytes=size, sha256=sha, created_by=created_by, note=note)
    db.add(v)
    db.flush()
    publish("document_version", document_id=doc.id, version=v.version, title=doc.title, by=created_by)
    return v


def create_document(db: Session, *, title: str, data: bytes, filename: str, created_by: str, category: str = "general",
                    project_id: int | None = None, task_id: int | None = None, owner_agent_id: str | None = None,
                    confidentiality: str = "internal", discipline: str | None = None,
                    tags: list[str] | None = None, note: str = "") -> Document:
    doc = Document(title=title, category=category, project_id=project_id, task_id=task_id,
                   owner_agent_id=owner_agent_id, confidentiality=confidentiality, discipline=discipline,
                   tags=tags or [])
    db.add(doc)
    db.flush()
    add_version(db, doc, data, filename, created_by, note or "Initial version")
    return doc


def generate_and_store(db: Session, *, fmt: str, template: str, title: str, sections: list[dict[str, Any]],
                       lang: str, created_by: str, project_id: int | None = None, task_id: int | None = None,
                       owner_agent_id: str | None = None, category: str = "deliverable") -> Document:
    data = generator.generate(fmt, title=title, sections=sections, template=template, lang=lang)
    slug = re.sub(r"[^\w\-]+", "_", title)[:80].strip("_") or "document"
    filename = f"{slug}.{fmt}"
    # New version if same task already produced a document with this title
    existing = None
    if task_id:
        existing = db.query(Document).filter_by(task_id=task_id, title=title, deleted=False).first()
    if existing:
        add_version(db, existing, data, filename, created_by, "Regenerated")
        return existing
    return create_document(db, title=title, data=data, filename=filename, created_by=created_by, category=category,
                           project_id=project_id, task_id=task_id, owner_agent_id=owner_agent_id,
                           tags=[template, fmt])


def latest_version(doc: Document) -> DocumentVersion | None:
    return doc.versions[-1] if doc.versions else None


def read_bytes(version: DocumentVersion) -> bytes:
    return storage().get(version.storage_key)


def read_text(doc: Document) -> str:
    v = latest_version(doc)
    if v is None:
        return ""
    return extract_text(read_bytes(v), v.filename)
