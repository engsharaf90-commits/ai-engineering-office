"""API, RBAC, workflows, documents and integrations honesty tests."""
from __future__ import annotations

import io

from sqlalchemy import select

from app.core.security import hash_password
from app.models import Task, User
from app.reports import generator
from app.services.storage import extract_text


def test_auth_required(client):
    assert client.get("/api/agents").status_code == 401
    assert client.post("/api/auth/login", json={"email": "ceo@office.local", "password": "wrong"}).status_code == 401


def test_viewer_cannot_approve_or_command(client, db):
    db.add(User(email="viewer@x.test", name="V", role="viewer", password_hash=hash_password("ViewerPass!123")))
    db.commit()
    tok = client.post("/api/auth/login", json={"email": "viewer@x.test", "password": "ViewerPass!123"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert client.post("/api/approvals/1/decide", json={"decision": "approve"}, headers=h).status_code == 403
    assert client.post("/api/system/automation/stop", headers=h).status_code == 403
    s = client.post("/api/chat/sessions", json={}, headers=h).json()
    assert client.post(f"/api/chat/sessions/{s['id']}/messages", json={"content": "do it"}, headers=h).status_code == 403


def test_agent_profiles_and_org_chart(client, ceo_headers):
    agents = client.get("/api/agents", headers=ceo_headers).json()
    assert len(agents) == 19
    prof = client.get("/api/agents/structural-engineer", headers=ceo_headers).json()
    for key in ("availability", "current_assignment", "task_history", "completed", "pending_tasks", "kpis", "documents",
                "memory", "timeline"):
        assert key in prof
    chart = client.get("/api/agents/org-chart", headers=ceo_headers).json()
    pm = chart["children"][0]
    assert pm["id"] == "project-manager"
    tom = next(c for c in pm["children"] if c["id"] == "technical-office-manager")
    assert len(tom["children"]) == 10
    assert client.post("/api/agents/structural-engineer/pause", headers=ceo_headers).json()["availability"] == "paused"


def test_command_center_routes_arabic_and_english(client, ceo_headers):
    s = client.post("/api/chat/sessions", json={}, headers=ceo_headers).json()
    r = client.post(f"/api/chat/sessions/{s['id']}/messages", json={"content": "Ask the LinkedIn Engineer to prepare five engineering posts."},
                    headers=ceo_headers).json()
    assert r["agent_id"] == "linkedin-marketing-engineer"
    r = client.post(f"/api/chat/sessions/{s['id']}/messages", json={"content": "اطلب من مهندس المناقصات تحليل المناقصة المرفقة"},
                    headers=ceo_headers).json()
    assert r["agent_id"] == "tender-engineer" and "تم استلام" in r["reply"]
    r = client.post(f"/api/chat/sessions/{s['id']}/messages", json={"content": "Prepare a complete monthly marketing strategy"},
                    headers=ceo_headers).json()
    assert r["agent_id"] == "project-manager"
    r = client.post(f"/api/chat/sessions/{s['id']}/messages", json={"content": "Show all overdue engineering deliverables"},
                    headers=ceo_headers).json()
    assert r["routing"] == "data_answer"


def test_briefing_workflow_produces_document(client, ceo_headers):
    run = client.post("/api/workflows/daily_morning_briefing/run", json={}, headers=ceo_headers).json()
    assert run["status"] == "succeeded", run
    assert "No data — Gmail is not connected" in run["output"]["markdown"]
    doc = client.get(f"/api/documents/{run['output']['document_id']}", headers=ceo_headers).json()
    assert doc["versions"][0]["filename"].endswith(".docx")
    assert client.get(f"/api/documents/{doc['id']}/download", headers=ceo_headers).status_code == 200


def test_pipeline_creates_chained_stages(client, ceo_headers, db):
    run = client.post("/api/workflows/tender_workflow/run", json={"title": "School RFP", "tender_id": 1}, headers=ceo_headers).json()
    stages = run["output"]["stages"]
    assert len(stages) == 5
    tasks = [db.scalar(select(Task).where(Task.code == c)) for c in stages]
    for prev, cur in zip(tasks, tasks[1:]):
        assert [d.id for d in cur.depends_on] == [prev.id]
    assert tasks[0].assigned_agent_id == "tender-engineer"
    assert "tender_submission" in tasks[-1].approval_requirements


def test_integrations_are_honest(client, ceo_headers):
    rows = {i["id"]: i for i in client.get("/api/integrations", headers=ceo_headers).json()}
    assert rows["gmail"]["status"] == "not_configured"
    assert rows["office_files"]["status"] == "connected" and rows["office_files"]["local"]
    assert client.post("/api/emails/sync", headers=ceo_headers).status_code == 400  # not connected -> no fake data
    client.post("/api/integrations/gmail/demo-on", headers=ceo_headers)
    emails = client.post("/api/emails/sync", headers=ceo_headers).json()
    assert emails["demo"] is True
    listed = client.get("/api/emails", headers=ceo_headers).json()
    assert all(e["is_demo"] and e["subject"].startswith("[DEMO]") for e in listed)


def test_document_generation_all_formats():
    sections = [{"heading": "Summary", "body": "- point one\n- point two"},
                {"heading": "Table", "table": {"columns": ["A", "B"], "rows": [[1, 2], [3, 4]]}}]
    for fmt in ("docx", "xlsx", "pptx", "pdf"):
        data = generator.generate(fmt, title="Test Report", sections=sections, template="engineering_report")
        assert len(data) > 1000
        text = extract_text(data, f"x.{fmt}")
        assert "Summary" in text or fmt == "pdf" or "point one" in text
    ar = generator.generate("docx", title="تقرير", sections=[{"heading": "ملخص", "body": "نص عربي"}], lang="ar")
    assert "نص عربي" in extract_text(ar, "x.docx")


def test_upload_with_knowledge_and_permanent_delete_gate(client, ceo_headers):
    files = {"file": ("brief.txt", io.BytesIO(b"Client brief: G+2 villa, plot 30x20 m."), "text/plain")}
    doc = client.post("/api/documents", files=files, data={"title": "Villa brief", "add_to_knowledge": "true",
                                                           "kb_category": "projects"}, headers=ceo_headers).json()
    hits = client.get("/api/knowledge/search", params={"q": "villa plot"}, headers=ceo_headers).json()
    assert hits and hits[0]["title"] == "Villa brief"
    appr = client.delete(f"/api/documents/{doc['id']}", params={"permanent": True}, headers=ceo_headers).json()
    assert appr["gate_type"] == "permanent_deletion" and appr["status"] == "pending"
    assert client.get(f"/api/documents/{doc['id']}", headers=ceo_headers).status_code == 200  # not deleted yet
    client.post(f"/api/approvals/{appr['id']}/decide", json={"decision": "approve"}, headers=ceo_headers)
    assert client.get(f"/api/documents/{doc['id']}", headers=ceo_headers).status_code == 404
    bad = {"file": ("evil.exe", io.BytesIO(b"MZ"), "application/octet-stream")}
    assert client.post("/api/documents", files=bad, headers=ceo_headers).status_code == 400


def test_kpis_and_usage_endpoints(client, ceo_headers):
    k = client.get("/api/dashboard/kpis", headers=ceo_headers).json()
    assert k["social_engagement"]["status"] == "no_data"
    assert "by_day" in client.get("/api/system/usage", headers=ceo_headers).json()
