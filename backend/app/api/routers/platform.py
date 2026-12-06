"""Documents, knowledge base, reports, integrations and automation/workflows."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import audit_user, get_or_404, to_dict
from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import get_current_user, require_ceo, require_manager
from app.governance.approvals import request_approval
from app.integrations.base import IntegrationError
from app.integrations.google import GoogleAdapter, new_state
from app.integrations.registry import ADAPTERS, get_adapter
from app.integrations.social import TokenAdapter
from app.knowledge import kb
from app.models import (
    Document, DocumentVersion, IntegrationLog, KnowledgeDoc, Project, Setting, User, Workflow, WorkflowRun,
)
from app.services import documents
from app.services.storage import StorageError, extract_text
from app.workflows.engine import run_workflow

router = APIRouter()
settings = get_settings()
CONF_ORDER = ["public", "internal", "confidential", "restricted"]


def _can_see(user: User, confidentiality: str) -> bool:
    return user.role == "ceo" or CONF_ORDER.index(confidentiality) <= CONF_ORDER.index("confidential")


# ====================================================================== documents
@router.get("/documents")
def list_documents(category: str | None = None, project_id: int | None = None, task_id: int | None = None,
                   q: str | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    qry = select(Document).where(Document.deleted.is_(False))
    if category:
        qry = qry.where(Document.category == category)
    if project_id:
        qry = qry.where(Document.project_id == project_id)
    if task_id:
        qry = qry.where(Document.task_id == task_id)
    if q:
        qry = qry.where(Document.title.ilike(f"%{q}%"))
    docs = [d for d in db.scalars(qry.order_by(Document.id.desc()).limit(500)) if _can_see(user, d.confidentiality)]
    return [to_dict(d, extra={"latest": to_dict(d.versions[-1]) if d.versions else None}) for d in docs]


@router.get("/documents/{doc_id}")
def get_document(doc_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    d = get_or_404(db, Document, doc_id)
    if d.deleted or not _can_see(user, d.confidentiality):
        raise HTTPException(404)
    return to_dict(d, extra={"versions": [to_dict(v) for v in d.versions]})


@router.post("/documents")
async def upload_document(request: Request, file: UploadFile = File(...), title: str = Form(""), category: str = Form("upload"),
                          project_id: int | None = Form(None), confidentiality: str = Form("internal"),
                          discipline: str | None = Form(None), add_to_knowledge: bool = Form(False),
                          kb_category: str | None = Form(None), db: Session = Depends(get_db), user: User = Depends(require_manager)):
    data = await file.read()
    try:
        doc = documents.create_document(db, title=title or file.filename, data=data, filename=file.filename,
                                        created_by=f"user:{user.id}", category=category, project_id=project_id,
                                        confidentiality=confidentiality, discipline=discipline)
    except StorageError as exc:
        raise HTTPException(400, str(exc))
    if add_to_knowledge:
        text = extract_text(data, file.filename)
        kb.ingest(db, title=doc.title, content=text, category=kb_category or "deliverables", source=f"document:{doc.id}",
                  project_id=project_id, confidentiality=confidentiality, document_version_id=doc.versions[-1].id)
    audit_user(db, request, user, "document.uploaded", "document", doc.id, filename=file.filename)
    db.commit()
    return to_dict(doc)


@router.post("/documents/{doc_id}/versions")
async def upload_version(doc_id: int, file: UploadFile = File(...), note: str = Form(""), db: Session = Depends(get_db),
                         user: User = Depends(require_manager)):
    d = get_or_404(db, Document, doc_id)
    try:
        v = documents.add_version(db, d, await file.read(), file.filename, f"user:{user.id}", note)
    except StorageError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return to_dict(v)


@router.get("/documents/{doc_id}/download")
def download(doc_id: int, version: int | None = None, request: Request = None, db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    d = get_or_404(db, Document, doc_id)
    if d.deleted or not _can_see(user, d.confidentiality):
        raise HTTPException(404)
    v = next((x for x in d.versions if x.version == version), None) if version else documents.latest_version(d)
    if v is None:
        raise HTTPException(404, "Version not found")
    audit_user(db, request, user, "document.downloaded", "document", doc_id, version=v.version)
    db.commit()
    from urllib.parse import quote

    return Response(documents.read_bytes(v), media_type=v.mime_type,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(v.filename)}",
                             "X-Content-Type-Options": "nosniff"})


@router.get("/documents/{doc_id}/preview")
def preview(doc_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    d = get_or_404(db, Document, doc_id)
    if d.deleted or not _can_see(user, d.confidentiality):
        raise HTTPException(404)
    v = documents.latest_version(d)
    return {"title": d.title, "mime_type": v.mime_type if v else None, "text": documents.read_text(d)[:50000]}


def _cad_file(db: Session, user: User, doc_id: int) -> tuple[Document, bytes, str]:
    from app.services import cad

    d = get_or_404(db, Document, doc_id)
    if d.deleted or not _can_see(user, d.confidentiality):
        raise HTTPException(404)
    v = documents.latest_version(d)
    kind = cad.kind_of(v.filename) if v else None
    if not kind:
        raise HTTPException(400, "Not a CAD/BIM file (supported: .dxf, .dwg, .ifc)")
    return d, documents.read_bytes(v), kind


@router.post("/documents/{doc_id}/cad-analysis")
def cad_analysis(doc_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Read-only analysis of a DXF/DWG/IFC file (no changes to the file)."""
    from app.services import cad

    d, data, kind = _cad_file(db, user, doc_id)
    try:
        res = {"dxf": cad.analyze_dxf, "dwg": cad.analyze_dwg, "ifc": cad.analyze_ifc}[kind](data)
    except cad.CadError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"document_id": d.id, "title": d.title, "kind": kind, **res}


@router.post("/documents/{doc_id}/clash-check")
def clash_check(doc_id: int, other_id: int | None = None, tolerance_m: float = 0.01, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    """Bounding-box clash check on one IFC model (between disciplines) or between two IFC models."""
    from app.services import cad

    d, data, kind = _cad_file(db, user, doc_id)
    other = None
    if other_id:
        _, other, kind_b = _cad_file(db, user, other_id)
        if kind_b != "ifc":
            raise HTTPException(400, "Clash check needs IFC models")
    if kind != "ifc":
        raise HTTPException(400, "Clash check needs IFC models")
    try:
        res = cad.clash_check(data, other, tolerance_m=max(0.0, min(tolerance_m, 1.0)))
    except cad.CadError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"document_id": d.id, "other_id": other_id, **res}


class DocPatch(BaseModel):
    title: str | None = None
    status: str | None = None
    category: str | None = None
    confidentiality: str | None = None
    revision: str | None = None


@router.patch("/documents/{doc_id}")
def patch_document(doc_id: int, body: DocPatch, request: Request, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    d = get_or_404(db, Document, doc_id)
    data = body.model_dump(exclude_unset=True)
    if data.get("status") == "issued" and user.role != "ceo":
        raise HTTPException(403, "Only the CEO can issue documents")
    for k, v in data.items():
        setattr(d, k, v)
    audit_user(db, request, user, "document.updated", "document", doc_id, **data)
    db.commit()
    return to_dict(d)


@router.delete("/documents/{doc_id}")
def archive_or_request_delete(doc_id: int, permanent: bool = False, db: Session = Depends(get_db),
                              user: User = Depends(require_manager)):
    """Soft-delete (archive) immediately; permanent deletion always goes through CEO approval."""
    d = get_or_404(db, Document, doc_id)
    if not permanent:
        d.deleted, d.status = True, "archived"
        db.commit()
        return {"archived": True}
    a = request_approval(db, action="delete_document", params={"document_id": d.id}, title=f"Permanently delete: {d.title}",
                         summary=f"{len(d.versions)} version(s) will be destroyed.", requested_by=f"user:{user.id}")
    db.commit()
    return to_dict(a)


@router.post("/documents/{doc_id}/share")
def request_share(doc_id: int, body: dict[str, str], db: Session = Depends(get_db), user: User = Depends(require_manager)):
    d = get_or_404(db, Document, doc_id)
    a = request_approval(db, action="share_external", params={"document_id": d.id, "email": body["email"]},
                         title=f"Share externally: {d.title} → {body['email']}",
                         summary=f"Confidentiality: {d.confidentiality}", requested_by=f"user:{user.id}")
    db.commit()
    return to_dict(a)


# ====================================================================== knowledge base
@router.get("/knowledge")
def list_knowledge(category: str | None = None, include_superseded: bool = False, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    q = select(KnowledgeDoc)
    if category:
        q = q.where(KnowledgeDoc.category == category)
    if not include_superseded:
        q = q.where(KnowledgeDoc.status != "superseded")
    return [to_dict(k, exclude={"content"}, extra={"excerpt": k.content[:300]}) for k in db.scalars(q.order_by(KnowledgeDoc.id.desc()))
            if _can_see(user, k.confidentiality)]


@router.get("/knowledge/categories")
def kb_categories(user: User = Depends(get_current_user)):
    return kb.CATEGORIES


@router.get("/knowledge/search")
def kb_search(q: str, category: str | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [h.as_dict() for h in kb.search(db, q, user_role=user.role, category=category, k=10)]


@router.get("/knowledge/{kid}")
def kb_get(kid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    k = get_or_404(db, KnowledgeDoc, kid)
    if not _can_see(user, k.confidentiality):
        raise HTTPException(404)
    history = []
    cur = k
    while cur and cur.supersedes_id:
        cur = db.get(KnowledgeDoc, cur.supersedes_id)
        if cur:
            history.append({"id": cur.id, "version": cur.version, "updated_at": cur.updated_at.isoformat()})
    return {**to_dict(k), "history": history}


class KnowledgeIn(BaseModel):
    title: str
    content: str
    category: str
    project_id: int | None = None
    confidentiality: str = "internal"
    access_departments: list[str] | None = None
    tags: list[str] = []
    language: str = "en"


@router.post("/knowledge")
def kb_create(body: KnowledgeIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    try:
        k = kb.ingest(db, **body.model_dump(), source=f"user:{user.id}")
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    audit_user(db, request, user, "knowledge.created", "knowledge", k.id)
    db.commit()
    return to_dict(k)


@router.put("/knowledge/{kid}")
def kb_new_version(kid: int, body: KnowledgeIn, request: Request, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    old = get_or_404(db, KnowledgeDoc, kid)
    if old.status == "superseded":
        raise HTTPException(400, "Edit the current version")
    k = kb.ingest(db, **body.model_dump(), source=f"user:{user.id}", supersedes=old)
    audit_user(db, request, user, "knowledge.versioned", "knowledge", k.id, supersedes=kid)
    db.commit()
    return to_dict(k)


@router.post("/knowledge/upload")
async def kb_upload(request: Request, file: UploadFile = File(...), category: str = Form(...), title: str = Form(""),
                    confidentiality: str = Form("internal"), project_id: int | None = Form(None),
                    db: Session = Depends(get_db), user: User = Depends(require_manager)):
    data = await file.read()
    try:
        doc = documents.create_document(db, title=title or file.filename, data=data, filename=file.filename,
                                        created_by=f"user:{user.id}", category="knowledge", project_id=project_id,
                                        confidentiality=confidentiality)
        k = kb.ingest(db, title=doc.title, content=extract_text(data, file.filename), category=category,
                      source=f"document:{doc.id}", project_id=project_id, confidentiality=confidentiality,
                      document_version_id=doc.versions[-1].id)
    except (StorageError, ValueError) as exc:
        raise HTTPException(400, str(exc))
    audit_user(db, request, user, "knowledge.uploaded", "knowledge", k.id)
    db.commit()
    return to_dict(k, exclude={"content"})


# ====================================================================== reports
class ReportIn(BaseModel):
    kind: str  # executive_briefing | end_of_day | project_progress
    project_id: int | None = None
    format: str = "pptx"


@router.post("/reports/generate")
def generate_report(body: ReportIn, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    if body.kind == "executive_briefing":
        run = run_workflow(db, "daily_morning_briefing", trigger="manual")
        db.commit()
        return {"workflow_run": to_dict(run)}
    if body.kind == "end_of_day":
        run = run_workflow(db, "end_of_day_report", trigger="manual")
        db.commit()
        return {"workflow_run": to_dict(run)}
    if body.kind == "project_progress":
        from app.services.reports import project_progress_report

        p = get_or_404(db, Project, body.project_id)
        doc = project_progress_report(db, p, body.format, f"user:{user.id}")
        db.commit()
        return {"document": to_dict(doc)}
    raise HTTPException(400, "Unknown report kind")


# ====================================================================== integrations
@router.get("/integrations")
def list_integrations(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    out = [a.info(db) for a in ADAPTERS.values()]
    db.commit()
    return out


@router.get("/integrations/{iid}/logs")
def integration_logs(iid: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [to_dict(l) for l in db.scalars(select(IntegrationLog).where(IntegrationLog.integration_id == iid)
                                            .order_by(IntegrationLog.id.desc()).limit(100))]


@router.get("/integrations/{iid}/authorize")
def authorize(iid: str, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    a = get_adapter(iid)
    if not isinstance(a, GoogleAdapter):
        raise HTTPException(400, "This integration does not use OAuth redirect")
    state = new_state()
    s = db.get(Setting, "oauth_state") or Setting(key="oauth_state")
    s.value = {"state": state, "integration": iid}
    db.add(s)
    db.commit()
    try:
        return {"url": a.authorize_url(state)}
    except IntegrationError as exc:
        raise HTTPException(400, str(exc))


@router.get("/integrations/google/callback")
def google_callback(code: str, state: str, db: Session = Depends(get_db)):
    s = db.get(Setting, "oauth_state")
    if not s or s.value.get("state") != state:
        raise HTTPException(400, "Invalid OAuth state")
    a = get_adapter(s.value["integration"])
    try:
        a.exchange_code(db, code)
    except IntegrationError as exc:
        db.commit()
        raise HTTPException(400, str(exc))
    db.delete(s)
    db.commit()
    return RedirectResponse(url="/integrations?connected=" + a.id)


@router.post("/integrations/{iid}/token")
def connect_token(iid: str, body: dict[str, str], request: Request, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    a = get_adapter(iid)
    if not isinstance(a, TokenAdapter):
        raise HTTPException(400, "This integration does not accept tokens")
    try:
        info = a.connect_token(db, body)
    except IntegrationError as exc:
        db.commit()
        raise HTTPException(400, str(exc))
    audit_user(db, request, user, "integration.connected", "integration", iid)
    db.commit()
    return info


@router.post("/integrations/{iid}/{action}")
def integration_action(iid: str, action: str, request: Request, body: dict[str, Any] | None = None,
                       db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    a = get_adapter(iid)
    row = a.record(db)
    try:
        if action == "test":
            res = a.test(db)
            if res.get("ok") and not a.local and row.mode == "live":
                a.set_status(db, "connected", "")
        elif action == "sync":
            res = a.sync(db)
        elif action == "demo-on":
            a.enable_demo(db)
            res = {"status": "demo"}
        elif action == "demo-off":
            row.status, row.mode, row.account_label = "not_configured", "live", None
            res = {"status": row.status}
        elif action == "revoke":
            a.revoke(db)
            res = {"status": row.status}
        elif action in ("enable", "disable"):
            row.enabled = action == "enable"
            res = {"enabled": row.enabled}
        elif action == "config":
            row.config = {**(row.config or {}), **(body or {})}
            res = {"config": row.config}
        else:
            raise HTTPException(404)
    except IntegrationError as exc:
        a.log(db, action, str(exc), level="error")
        db.commit()
        raise HTTPException(400, str(exc))
    audit_user(db, request, user, f"integration.{action}", "integration", iid)
    db.commit()
    return res


# ====================================================================== workflows
@router.get("/workflows")
def list_workflows(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    out = []
    for w in db.scalars(select(Workflow).order_by(Workflow.kind, Workflow.id)):
        last = db.scalar(select(WorkflowRun).where(WorkflowRun.workflow_id == w.id).order_by(WorkflowRun.id.desc()))
        out.append(to_dict(w, extra={"last_run": to_dict(last, exclude={"steps"}) if last else None}))
    return out


class WorkflowPatch(BaseModel):
    enabled: bool | None = None
    cron: str | None = None


@router.patch("/workflows/{wid}")
def patch_workflow(wid: str, body: WorkflowPatch, request: Request, db: Session = Depends(get_db), user: User = Depends(require_ceo)):
    w = get_or_404(db, Workflow, wid)
    if body.cron is not None:
        from apscheduler.triggers.cron import CronTrigger

        try:
            CronTrigger.from_crontab(body.cron)
        except ValueError as exc:
            raise HTTPException(400, f"Invalid cron: {exc}")
        w.cron = body.cron
    if body.enabled is not None:
        w.enabled = body.enabled
    audit_user(db, request, user, "workflow.updated", "workflow", wid, **body.model_dump(exclude_unset=True))
    db.commit()
    return to_dict(w)


@router.post("/workflows/{wid}/run")
def run_wf(wid: str, params: dict[str, Any] | None = None, db: Session = Depends(get_db), user: User = Depends(require_manager)):
    w = get_or_404(db, Workflow, wid)
    if not w.enabled:
        raise HTTPException(400, "Workflow is disabled")
    try:
        run = run_workflow(db, wid, trigger="manual", params={**(params or {}), "created_by": f"user:{user.id}"})
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()
    return to_dict(run)


@router.get("/workflows/{wid}/runs")
def wf_runs(wid: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [to_dict(r) for r in db.scalars(select(WorkflowRun).where(WorkflowRun.workflow_id == wid).order_by(WorkflowRun.id.desc()).limit(50))]
