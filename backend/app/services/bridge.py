"""Desktop bridge: lets AI employees work with AutoCAD and Revit running on the CEO's own Windows PC.

How it works
------------
* The CEO creates a bridge key in Integrations and runs `bridge/office_bridge.py` on the PC.
* The bridge polls this server for commands and posts results back (outbound HTTPS only — nothing on the PC is
  opened to the internet).
* Read-only commands (model info, layers, quantities, exports to new files) run straight away.
* Commands that change a drawing or model are refused unless the CEO switched "allow modifications" on, and even
  then each one waits in the Approval Center; only the approved executor in `services/handlers.py` releases it to
  the bridge. The bridge itself always works on a copy (AutoCAD: "<name>_AI_<time>.dwg"; Revit: Save As a copy
  before any change) and never saves over the original file.
"""
from __future__ import annotations

import hashlib
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.events import audit, publish
from app.models import BridgeCommand, Setting

TOKEN_KEY = "bridge.token_hash"
ALLOW_KEY = "bridge.allow_modifications"
SEEN_KEY = "bridge.last_seen"
ONLINE_SECONDS = 45
PENDING_TTL = timedelta(minutes=15)
RUNNING_TTL = timedelta(minutes=30)
MAX_FILE_BYTES = 200 * 1024 * 1024

# action -> (modifies drawing/model, description, params hint)
ACTIONS: dict[str, dict[str, tuple[bool, str, str]]] = {
    "autocad": {
        "info": (False, "AutoCAD version, open drawings, active drawing units, layer and entity counts", "{}"),
        "list_layers": (False, "Layers of the active drawing with on/frozen/locked state and entity counts", "{}"),
        "query_entities": (False, "Entities of the active drawing (type, layer, length, area, text)",
                           "{layer?: str, type?: str e.g. 'AcDbPolyline', limit?: int<=2000}"),
        "areas": (False, "Areas of closed polylines/circles/hatches, summed per layer", "{layer?: str}"),
        "export_pdf": (False, "Plot the active drawing (copy) to PDF and store it in Documents",
                       "{layout?: str, plot_config?: 'DWG To PDF.pc3'}"),
        "export_dxf": (False, "Save a DXF copy of the active drawing and store it in Documents (then use cad_analyze)",
                       "{}"),
        "open_document": (False, "Open a DXF/DWG from Documents in AutoCAD on the CEO's PC (as a new file)",
                          "{document_id: int}"),
        "draw": (True, "Draw on a COPY of the active drawing (or a new drawing) and save the copy",
                 "{new_drawing?: bool, entities: [{type: line|polyline|rect|circle|text, layer?, ...}] "
                 "(same shapes as cad_generate_dxf), layers?: [{name, color}]}"),
    },
    "revit": {
        "info": (False, "Revit version, model title/path, workshared?, levels, phases, element counts per category",
                 "{}"),
        "query_elements": (False, "Elements of a category with chosen parameters",
                           "{category: 'OST_Walls'|'OST_Doors'|..., parameters?: [str], limit?: int<=2000}"),
        "room_schedule": (False, "Rooms: number, name, level, area (m2), perimeter (m), volume (m3)", "{}"),
        "quantities": (False, "Counts and Area/Volume/Length per type for given categories",
                       "{categories: ['OST_Walls', 'OST_Floors', ...]}"),
        "warnings": (False, "Model warnings (review list)", "{}"),
        "export_ifc": (False, "Export the model to IFC and store it in Documents (then cad_analyze / bim_clash_check)",
                       "{}"),
        "create_levels": (True, "Create levels on a COPY of the model", "{levels: [{name: str, elevation_m: float}]}"),
        "create_sheets": (True, "Create sheets on a COPY of the model",
                          "{sheets: [{number: str, name: str}], titleblock?: str}"),
        "set_parameters": (True, "Set parameter values on elements of a COPY of the model",
                           "{changes: [{element_id: int, parameter: str, value: str|number}]}"),
        "run_script": (True, "Run a script from Documents (made with revit_script) on a COPY of the model",
                       "{document_id: int}"),
    },
}


class BridgeError(ValueError):
    pass


def now() -> datetime:
    return datetime.now(timezone.utc)


def _get(db: Session, key: str, default=None):
    s = db.get(Setting, key)
    return s.value if s is not None else default


def _set(db: Session, key: str, value: Any) -> None:
    s = db.get(Setting, key)
    if s is None:
        db.add(Setting(key=key, value=value))
    else:
        s.value = value


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------- key & settings (CEO)
def new_token(db: Session) -> str:
    token = "aieo_bridge_" + secrets.token_urlsafe(32)
    _set(db, TOKEN_KEY, _hash(token))
    return token


def revoke_token(db: Session) -> None:
    s = db.get(Setting, TOKEN_KEY)
    if s is not None:
        db.delete(s)


def verify_token(db: Session, token: str | None) -> bool:
    h = _get(db, TOKEN_KEY)
    return bool(token and h and secrets.compare_digest(h, _hash(token)))


def modifications_allowed(db: Session) -> bool:
    return bool(_get(db, ALLOW_KEY, False))


def set_modifications_allowed(db: Session, allowed: bool) -> None:
    _set(db, ALLOW_KEY, bool(allowed))


def status(db: Session) -> dict[str, Any]:
    seen = _get(db, SEEN_KEY) or {}
    at = datetime.fromisoformat(seen["at"]) if seen.get("at") else None
    recent = db.scalars(select(BridgeCommand).order_by(BridgeCommand.id.desc()).limit(20)).all()
    return {
        "configured": bool(_get(db, TOKEN_KEY)),
        "online": bool(at and now() - at < timedelta(seconds=ONLINE_SECONDS)),
        "last_seen": seen.get("at"), "apps": seen.get("apps", {}), "bridge_version": seen.get("version"),
        "allow_modifications": modifications_allowed(db),
        "actions": {app: {k: {"modifies": v[0], "description": v[1]} for k, v in acts.items()}
                    for app, acts in ACTIONS.items()},
        "recent": [{"id": c.id, "app": c.app, "action": c.action, "status": c.status, "modifies": c.modifies,
                    "requested_by": c.requested_by, "created_at": c.created_at.isoformat(), "error": c.error}
                   for c in recent],
    }


def app_online(db: Session, app: str) -> bool:
    seen = _get(db, SEEN_KEY) or {}
    if not seen.get("at") or now() - datetime.fromisoformat(seen["at"]) >= timedelta(seconds=ONLINE_SECONDS):
        return False
    return bool((seen.get("apps") or {}).get(app, {}).get("available"))


# ---------------------------------------------------------------- commands (agents)
def enqueue(db: Session, *, app: str, action: str, params: dict[str, Any] | None, requested_by: str,
            task_id: int | None = None, reason: str = "") -> BridgeCommand:
    """Create a command. Modifying commands go to the Approval Center and are released only after approval."""
    from app.governance.approvals import request_approval

    spec = ACTIONS.get(app, {}).get(action)
    if spec is None:
        raise BridgeError(f"Unknown {app} action '{action}'. Available: {', '.join(ACTIONS.get(app, {}))}")
    modifies = spec[0]
    params = dict(params or {})
    if action in ("open_document", "run_script"):
        from app.models import Document
        from app.services import documents

        doc = db.get(Document, int(params.get("document_id") or 0))
        v = documents.latest_version(doc) if doc is not None and not doc.deleted else None
        if v is None:
            raise BridgeError("params.document_id must name an existing document")
        name = v.filename.lower()
        if action == "open_document" and not name.endswith((".dxf", ".dwg")):
            raise BridgeError("open_document needs a .dxf or .dwg document")
        if action == "run_script" and not (doc.category == "script" and "pyrevit" in (doc.tags or []) and name.endswith(".py")):
            raise BridgeError("run_script needs a pyRevit script made with revit_script (target 'pyrevit')")
        if doc.confidentiality == "restricted":
            raise BridgeError("Restricted documents are not sent to the desktop bridge")
        params["document_id"] = doc.id
    if modifies and not modifications_allowed(db):
        raise BridgeError("Changing drawings/models on the CEO's PC is switched off. Ask the CEO to enable "
                          "'Allow changes (on copies, with approval)' in Integrations → Desktop bridge, or prepare "
                          "a script with revit_script / a drawing with cad_generate_dxf instead.")
    cmd = BridgeCommand(app=app, action=action, params=params, modifies=modifies, requested_by=requested_by,
                        task_id=task_id, status="awaiting_approval" if modifies else "pending")
    db.add(cmd)
    db.flush()
    if modifies:
        appr = request_approval(
            db, action="desktop_modification", params={"command_id": cmd.id},
            title=f"{'AutoCAD' if app == 'autocad' else 'Revit'}: {action.replace('_', ' ')} (on a copy)",
            summary=(reason or spec[1]) + f"\n\nParameters: {params or {}}",
            requested_by=requested_by, task_id=task_id,
            risk_notes="Runs on the CEO's PC on a COPY of the open drawing/model. The original file is not saved over. "
                       "Review the result before using it.")
        cmd.approval_id = appr.id
    audit(db, "agent" if requested_by.startswith("agent:") else "user", requested_by, "bridge.command_created", "bridge_command", cmd.id, app=app, command=action,
          modifies=modifies)
    return cmd


def release(db: Session, cmd: BridgeCommand) -> None:
    """Called only by the approved `desktop_modification` executor."""
    if cmd.status != "awaiting_approval":
        raise BridgeError(f"Command {cmd.id} is {cmd.status}")
    cmd.status, cmd.created_at = "pending", now()


def wait_for(command_id: int, timeout_s: float, poll_s: float = 1.0) -> BridgeCommand:
    """Poll with fresh sessions (the bridge writes from another request) until finished or timeout."""
    deadline = time.monotonic() + max(0.0, timeout_s)
    while True:
        with SessionLocal() as s:
            cmd = s.get(BridgeCommand, command_id)
            if cmd is None:
                raise BridgeError("Command disappeared")
            if cmd.status in ("done", "failed", "rejected", "expired") or time.monotonic() >= deadline:
                s.expunge(cmd)
                return cmd
        time.sleep(poll_s)


# ---------------------------------------------------------------- bridge side
def heartbeat(db: Session, apps: dict[str, Any], version: str | None) -> None:
    _set(db, SEEN_KEY, {"at": now().isoformat(), "apps": apps or {}, "version": version})


def _expire(db: Session) -> None:
    t = now()
    for c in db.scalars(select(BridgeCommand).where(BridgeCommand.status == "pending",
                                                    BridgeCommand.created_at < t - PENDING_TTL)):
        c.status, c.error, c.finished_at = "expired", "The desktop bridge did not pick this up in time", t
    for c in db.scalars(select(BridgeCommand).where(BridgeCommand.status == "running",
                                                    BridgeCommand.picked_at < t - RUNNING_TTL)):
        c.status, c.error, c.finished_at = "failed", "No result from the desktop bridge (timed out)", t


def next_command(db: Session, apps: list[str]) -> BridgeCommand | None:
    from app.orchestration.runner import automation_stopped

    _expire(db)
    if automation_stopped(db):  # the kill switch also stops the desktop bridge
        return None
    cmd = db.scalars(select(BridgeCommand).where(BridgeCommand.status == "pending", BridgeCommand.app.in_(apps))
                     .order_by(BridgeCommand.id).limit(1).with_for_update(skip_locked=True)).first()
    if cmd is not None:
        cmd.status, cmd.picked_at = "running", now()
    return cmd


def complete(db: Session, cmd: BridgeCommand, *, ok: bool, result: dict | None, error: str | None) -> None:
    if cmd.status != "running":
        raise BridgeError(f"Command {cmd.id} is {cmd.status}, not running")
    cmd.status = "done" if ok else "failed"
    cmd.result = {**(cmd.result or {}), **(result or {})}
    cmd.error = (error or "")[:4000] or None
    cmd.finished_at = now()
    audit(db, "system", "desktop-bridge", "bridge.command_finished", "bridge_command", cmd.id, ok=ok, command=cmd.action)
    publish("bridge_command", id=cmd.id, status=cmd.status, task_id=cmd.task_id)


def attach_file(db: Session, cmd: BridgeCommand, *, filename: str, data: bytes) -> int:
    from app.services import documents

    if cmd.status != "running":
        raise BridgeError("Files can only be attached while the command is running")
    if len(data) > MAX_FILE_BYTES:
        raise BridgeError("File too large")
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    category = {"pdf": "drawing", "dxf": "drawing", "dwg": "drawing", "ifc": "model", "csv": "schedule",
                "xlsx": "schedule"}.get(ext, "general")
    task = None
    if cmd.task_id:
        from app.models import Task

        task = db.get(Task, cmd.task_id)
    doc = documents.create_document(
        db, title=f"{'AutoCAD' if cmd.app == 'autocad' else 'Revit'} {cmd.action} — {filename}", data=data,
        filename=filename, created_by="desktop-bridge", category=category, task_id=cmd.task_id,
        project_id=task.project_id if task else None, tags=["desktop-bridge", cmd.app],
        note=f"Exported by the desktop bridge (command {cmd.id}).")
    cmd.result = {**(cmd.result or {}), "documents": [*(cmd.result or {}).get("documents", []), doc.id]}
    return doc.id
