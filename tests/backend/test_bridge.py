"""Desktop bridge (AutoCAD / Revit on the CEO's PC): key, polling, read commands, approval-gated changes, kill switch."""
from __future__ import annotations

import importlib.util
import threading
import time
from pathlib import Path

from app.models import Agent, Approval, BridgeCommand, Document
from app.orchestration import tasks as T
from app.orchestration.context import ToolContext
from app.orchestration.tools import run_tool

ROOT = Path(__file__).resolve().parents[2]
ONLINE = {"autocad": {"available": True, "version": "25.0"}, "revit": {"available": True, "version": "2025"}}


def _key(client, h) -> dict:
    token = client.post("/api/bridge/token", headers=h).json()["token"]
    return {"X-Bridge-Key": token}


def _ctx(db, agent="architectural-engineer"):
    t = T.create_task(db, title="cad", department="technical", assigned_agent_id=agent)
    db.commit()
    return ToolContext(db=db, agent=db.get(Agent, agent), task=t)


def test_bridge_key_required(client, ceo_headers):
    assert client.post("/api/bridge/poll", json={"apps": ONLINE}).status_code == 401
    k = _key(client, ceo_headers)
    assert client.post("/api/bridge/poll", json={"apps": ONLINE}, headers=k).json()["command"] is None
    client.delete("/api/bridge/token", headers=ceo_headers)
    assert client.post("/api/bridge/poll", json={"apps": ONLINE}, headers=k).status_code == 401


def test_agent_command_fails_fast_when_bridge_offline(db):
    out = run_tool(_ctx(db), "autocad_command", {"action": "info"})
    assert "offline" in out["error"]


def test_read_command_round_trip(db, client, ceo_headers):
    k = _key(client, ceo_headers)
    client.post("/api/bridge/poll", json={"apps": {"autocad": {"available": False}}}, headers=k)  # heartbeat only
    ctx = _ctx(db)
    assert "not reachable" in run_tool(ctx, "autocad_command", {"action": "info"})["error"]
    client.post("/api/bridge/poll", json={"apps": {"autocad": {"available": False}}, "version": "1"}, headers=k)
    out: dict = {}
    # mark AutoCAD available, then run the tool in a thread (it waits) while the "bridge" answers
    from app.core.db import SessionLocal
    from app.services import bridge

    with SessionLocal() as s:
        bridge.heartbeat(s, ONLINE, "1")
        s.commit()
    th = threading.Thread(target=lambda: out.update(run_tool(ctx, "autocad_command", {"action": "areas", "wait_seconds": 15})))
    th.start()
    cmd = None
    for _ in range(50):
        cmd = client.post("/api/bridge/poll", json={"apps": ONLINE}, headers=k).json()["command"]
        if cmd:
            break
        time.sleep(0.2)
    assert cmd and cmd["app"] == "autocad" and cmd["action"] == "areas" and not cmd["modifies"]
    up = client.post(f"/api/bridge/commands/{cmd['id']}/file", headers=k, files={"file": ("plan.pdf", b"%PDF-1.4 x")})
    assert up.status_code == 200
    r = client.post(f"/api/bridge/commands/{cmd['id']}/result", headers=k,
                    json={"ok": True, "result": {"closed_shapes_per_layer": [{"layer": "ROOMS", "area_m2": 46.0}]}})
    assert r.json()["status"] == "done"
    th.join(20)
    assert out["status"] == "done" and "<external_content" in out["result"] and "46.0" in out["result"]
    assert db.get(Document, out["documents"][0]).task_id == ctx.task.id
    # a finished command cannot be answered twice
    assert client.post(f"/api/bridge/commands/{cmd['id']}/result", headers=k, json={"ok": True}).status_code == 409


def test_changes_need_switch_and_ceo_approval(db, client, ceo_headers):
    k = _key(client, ceo_headers)
    client.post("/api/bridge/poll", json={"apps": ONLINE}, headers=k)
    ctx = _ctx(db, "bim-coordinator")
    args = {"action": "create_levels", "params": {"levels": [{"name": "L5", "elevation_m": 15}]}}
    assert "switched off" in run_tool(ctx, "revit_command", args)["error"]

    client.put("/api/bridge/settings", json={"allow_modifications": True}, headers=ceo_headers)
    out = run_tool(ctx, "revit_command", args)
    assert out["status"] == "awaiting_approval" and out["approval_id"]
    # not released to the bridge before approval
    assert client.post("/api/bridge/poll", json={"apps": ONLINE}, headers=k).json()["command"] is None
    client.post(f"/api/approvals/{out['approval_id']}/decide", json={"decision": "approve"}, headers=ceo_headers)
    cmd = client.post("/api/bridge/poll", json={"apps": ONLINE}, headers=k).json()["command"]
    assert cmd["id"] == out["command_id"] and cmd["modifies"] is True

    out2 = run_tool(ctx, "revit_command", args)
    client.post(f"/api/approvals/{out2['approval_id']}/decide", json={"decision": "reject"}, headers=ceo_headers)
    db.expire_all()
    assert db.get(BridgeCommand, out2["command_id"]).status == "rejected"
    assert db.get(Approval, out2["approval_id"]).gate_type == "desktop_modification"


def test_run_script_only_accepts_office_pyrevit_scripts(db, client, ceo_headers):
    k = _key(client, ceo_headers)
    client.post("/api/bridge/poll", json={"apps": ONLINE}, headers=k)
    client.put("/api/bridge/settings", json={"allow_modifications": True}, headers=ceo_headers)
    ctx = _ctx(db, "bim-coordinator")
    s = run_tool(ctx, "revit_script", {"title": "Levels", "target": "pyrevit", "template": "create_levels"})
    d = run_tool(ctx, "revit_script", {"title": "Levels", "target": "dynamo", "template": "create_levels"})
    assert "pyRevit script" in run_tool(ctx, "revit_command", {"action": "run_script", "params": {"document_id": d["document_id"]}})["error"]
    ok = run_tool(ctx, "revit_command", {"action": "run_script", "params": {"document_id": s["document_id"]}})
    client.post(f"/api/approvals/{ok['approval_id']}/decide", json={"decision": "approve"}, headers=ceo_headers)
    cmd = client.post("/api/bridge/poll", json={"apps": ONLINE}, headers=k).json()["command"]
    r = client.get(f"/api/bridge/commands/{cmd['id']}/document", headers=k)
    assert r.status_code == 200 and b"pyrevit" in r.content


def test_kill_switch_stops_bridge(db, client, ceo_headers):
    k = _key(client, ceo_headers)
    client.post("/api/bridge/poll", json={"apps": ONLINE}, headers=k)
    ctx = _ctx(db)
    from app.services import bridge

    cmd = bridge.enqueue(db, app="autocad", action="info", params={}, requested_by=ctx.actor)
    db.commit()
    client.post("/api/system/automation/stop", headers=ceo_headers)
    assert client.post("/api/bridge/poll", json={"apps": ONLINE}, headers=k).json()["command"] is None
    client.post("/api/system/automation/resume", headers=ceo_headers)
    assert client.post("/api/bridge/poll", json={"apps": ONLINE}, headers=k).json()["command"]["id"] == cmd.id


def test_marketing_agents_have_no_desktop_access(db):
    ctx = _ctx(db, "linkedin-marketing-engineer")
    assert "not permitted" in run_tool(ctx, "autocad_command", {"action": "info"})["error"]


def test_desktop_program_refuses_changes_when_switched_off():
    spec = importlib.util.spec_from_file_location("office_bridge", ROOT / "bridge" / "office_bridge.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    class FakeAcad:
        def info(self, p):
            return {"autocad_version": "25.0"}

        def draw(self, p):  # pragma: no cover - must never be reached
            raise AssertionError("draw ran although changes are off")

    ok, res, err = mod.handle({"id": 1, "app": "autocad", "action": "draw", "modifies": True}, None, FakeAcad(), None, False)
    assert not ok and "switched off" in err
    ok, res, err = mod.handle({"id": 2, "app": "autocad", "action": "_doc", "modifies": False}, None, FakeAcad(), None, False)
    assert not ok and "Unknown" in err
    ok, res, err = mod.handle({"id": 3, "app": "autocad", "action": "info", "modifies": False}, None, FakeAcad(), None, False)
    assert ok and res["autocad_version"] == "25.0"
