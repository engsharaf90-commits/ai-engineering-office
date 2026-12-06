"""Desktop bridge API: the CEO manages the bridge key; the bridge program on the CEO's PC polls for commands."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.common import audit_user
from app.core.db import get_db
from app.core.security import get_current_user, require_ceo
from app.models import BridgeCommand, Document, User
from app.services import bridge, documents

router = APIRouter(prefix="/bridge")


# ---------------------------------------------------------------- CEO / dashboard
@router.get("/status")
def bridge_status(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return bridge.status(db)


@router.post("/token")
def create_token(request: Request, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    token = bridge.new_token(db)
    audit_user(db, request, user, "bridge.key_created", "bridge", "key")
    db.commit()
    return {"token": token, "note": "Shown once. Paste it into office_bridge.ini on your PC."}


@router.delete("/token")
def delete_token(request: Request, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    bridge.revoke_token(db)
    audit_user(db, request, user, "bridge.key_revoked", "bridge", "key")
    db.commit()
    return {"revoked": True}


class BridgeSettings(BaseModel):
    allow_modifications: bool


@router.put("/settings")
def update_settings(body: BridgeSettings, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_ceo)):
    bridge.set_modifications_allowed(db, body.allow_modifications)
    audit_user(db, request, user, "bridge.settings_updated", "bridge", "settings",
               allow_modifications=body.allow_modifications)
    db.commit()
    return {"allow_modifications": body.allow_modifications}


# ---------------------------------------------------------------- bridge program (X-Bridge-Key)
def bridge_auth(x_bridge_key: str | None = Header(default=None), db: Session = Depends(get_db)) -> Session:
    if not bridge.verify_token(db, x_bridge_key):
        raise HTTPException(401, "Invalid bridge key")
    return db


def _running(db: Session, cmd_id: int) -> BridgeCommand:
    cmd = db.get(BridgeCommand, cmd_id)
    if cmd is None or cmd.status != "running":
        raise HTTPException(409, "Command is not running")
    return cmd


class Poll(BaseModel):
    apps: dict[str, Any] = {}       # {"autocad": {"available": true, "version": "..."}, "revit": {...}}
    version: str | None = None


@router.post("/poll")
def poll(body: Poll, db: Session = Depends(bridge_auth)):
    bridge.heartbeat(db, body.apps, body.version)
    available = [k for k, v in (body.apps or {}).items() if isinstance(v, dict) and v.get("available")]
    cmd = bridge.next_command(db, available) if available else None
    db.commit()
    if cmd is None:
        return {"command": None, "allow_modifications": bridge.modifications_allowed(db)}
    return {"command": {"id": cmd.id, "app": cmd.app, "action": cmd.action, "params": cmd.params,
                        "modifies": cmd.modifies}, "allow_modifications": bridge.modifications_allowed(db)}


class Result(BaseModel):
    ok: bool
    result: dict[str, Any] | None = None
    error: str | None = None


@router.post("/commands/{cmd_id}/result")
def post_result(cmd_id: int, body: Result, db: Session = Depends(bridge_auth)):
    cmd = _running(db, cmd_id)
    bridge.complete(db, cmd, ok=body.ok, result=body.result, error=body.error)
    db.commit()
    return {"status": cmd.status}


@router.post("/commands/{cmd_id}/file")
async def post_file(cmd_id: int, file: UploadFile = File(...), db: Session = Depends(bridge_auth)):
    cmd = _running(db, cmd_id)
    data = await file.read()
    try:
        doc_id = bridge.attach_file(db, cmd, filename=file.filename or "export.bin", data=data)
    except (bridge.BridgeError, ValueError) as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {"document_id": doc_id}


@router.get("/commands/{cmd_id}/document")
def command_document(cmd_id: int, db: Session = Depends(bridge_auth)):
    """The bridge may download only the document named in the running command (open_document / run_script)."""
    cmd = _running(db, cmd_id)
    doc_id = (cmd.params or {}).get("document_id")
    doc = db.get(Document, int(doc_id)) if doc_id else None
    if doc is None or doc.deleted:
        raise HTTPException(404, "Document not found")
    if doc.confidentiality == "restricted":
        raise HTTPException(403, "Restricted documents are not sent to the desktop bridge")
    v = documents.latest_version(doc)
    from urllib.parse import quote

    return Response(documents.read_bytes(v), media_type="application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(v.filename)}"})
