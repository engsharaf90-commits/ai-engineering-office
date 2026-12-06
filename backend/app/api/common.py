"""Shared API helpers."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.events import audit


def to_dict(obj: Any, exclude: set[str] | None = None, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    exclude = (exclude or set()) | {"password_hash", "encrypted_credentials", "embedding"}
    out = {}
    for col in inspect(obj).mapper.column_attrs:
        if col.key in exclude:
            continue
        v = getattr(obj, col.key)
        if isinstance(v, (datetime, date)):
            v = v.isoformat()
        elif isinstance(v, bytes):
            continue
        out[col.key] = v
    if extra:
        out.update(extra)
    return out


def get_or_404(db: Session, model: Any, key: Any) -> Any:
    obj = db.get(model, key)
    if obj is None:
        raise HTTPException(404, f"{model.__name__} not found")
    return obj


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def audit_user(db: Session, request: Request, user, action: str, target_type: str | None = None,
               target_id: Any = None, **details: Any) -> None:
    audit(db, "user", user.id, action, target_type, target_id, ip=client_ip(request), **details)


def paginate(q, limit: int, offset: int):
    return q.limit(min(max(limit, 1), 500)).offset(max(offset, 0))
