"""CAD/BIM: DXF/IFC reading, clash checks, DXF generation, Revit scripts, agent tools and API endpoints."""
from __future__ import annotations

import ast

import pytest

from app.models import Agent, Document, Task
from app.orchestration import tasks as T
from app.orchestration.context import ToolContext
from app.orchestration.tools import run_tool
from app.services import cad, documents

ifcopenshell = pytest.importorskip("ifcopenshell")


def _plan() -> bytes:
    spec = {"units": "m",
            "rooms": [{"name": "Living", "origin": [0, 0], "width": 6, "height": 5},
                      {"name": "Bedroom", "origin": [6, 0], "width": 4, "height": 4}],
            "entities": [{"type": "line", "start": [0, 0], "end": [10, 0], "layer": "A-WALL"},
                         {"type": "dimension", "p1": [0, 0], "p2": [6, 0]},
                         {"type": "text", "insert": [0, 6], "text": "غرفة"}]}
    return cad.generate_dxf(spec, title="Test plan")


def _model(elements) -> bytes:
    import numpy as np
    import ifcopenshell.api as api

    f = ifcopenshell.file(schema="IFC4")
    proj = api.run("root.create_entity", f, ifc_class="IfcProject", name="Test")
    api.run("unit.assign_unit", f)
    ctx = api.run("context.add_context", f, context_type="Model")
    body = api.run("context.add_context", f, context_type="Model", context_identifier="Body",
                   target_view="MODEL_VIEW", parent=ctx)
    site = api.run("root.create_entity", f, ifc_class="IfcSite", name="Site")
    bld = api.run("root.create_entity", f, ifc_class="IfcBuilding", name="B")
    st = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="GF")
    api.run("aggregate.assign_object", f, relating_object=proj, products=[site])
    api.run("aggregate.assign_object", f, relating_object=site, products=[bld])
    api.run("aggregate.assign_object", f, relating_object=bld, products=[st])
    for cls, x in elements:
        w = api.run("root.create_entity", f, ifc_class=cls, name=f"{cls}-{x}")
        rep = api.run("geometry.add_wall_representation", f, context=body, length=5, height=3, thickness=0.3)
        api.run("geometry.assign_representation", f, product=w, representation=rep)
        m = np.eye(4)
        m[0][3] = x
        api.run("geometry.edit_object_placement", f, product=w, matrix=m)
        api.run("spatial.assign_container", f, relating_structure=st, products=[w])
    return f.to_string().encode()


def test_dxf_generate_and_analyse_reads_real_areas():
    a = cad.analyze_dxf(_plan())
    room = next(x for x in a["layers"] if x["layer"] == "A-ROOM")
    assert room["closed_shapes"] == 2
    assert room["closed_area"]["m2"] == pytest.approx(46.0)
    assert a["dimension_count"] >= 1
    assert any(cad.PRELIM_STAMP in t for t in a["texts_sample"])


def test_bad_files_raise_cad_error():
    with pytest.raises(cad.CadError):
        cad.analyze_dxf(b"not a drawing")
    with pytest.raises(cad.CadError):
        cad.analyze_ifc(b"not a model")


def test_ifc_analysis_and_clashes():
    ma = _model([("IfcWall", 0), ("IfcColumn", 2)])
    r = cad.analyze_ifc(ma)
    assert r["element_counts"].get("IfcWall") == 1 and r["element_counts"].get("IfcColumn") == 1
    assert cad.clash_check(ma)["potential_clashes"] == 1          # wall (architecture) × column (structure)
    assert cad.clash_check(ma, _model([("IfcWall", 1)]))["potential_clashes"] == 2
    assert cad.clash_check(_model([("IfcWall", 0), ("IfcColumn", 20)]))["potential_clashes"] == 0


@pytest.mark.parametrize("template", sorted(cad.TEMPLATES))
@pytest.mark.parametrize("target", ["pyrevit", "dynamo"])
def test_revit_scripts_are_valid_python(template, target):
    fn, code = cad.revit_script(target=target, template=template, params=None, custom_code=None, title="T", author="t")
    ast.parse(code)
    assert fn.endswith(".py")


def test_revit_script_rejects_invalid_code():
    with pytest.raises(cad.CadError):
        cad.revit_script(target="pyrevit", template=None, params=None, custom_code="def (:", title="x", author="t")


def test_agent_cad_tools(db):
    t = T.create_task(db, title="plan", department="technical", assigned_agent_id="architectural-engineer")
    ctx = ToolContext(db=db, agent=db.get(Agent, "architectural-engineer"), task=t)
    out = run_tool(ctx, "cad_generate_dxf", {"title": "Ground floor sketch", "spec": {
        "units": "m", "rooms": [{"name": "Office", "origin": [0, 0], "width": 4, "height": 5}]}})
    doc = db.get(Document, out["document_id"])
    assert doc.category == "drawing" and "preliminary" in doc.tags
    res = run_tool(ctx, "cad_analyze", {"document_id": doc.id})
    room = next(x for x in res["layers"] if x["layer"] == "A-ROOM")
    assert room["closed_area"]["m2"] == pytest.approx(20.0)
    assert "<external_content" in res["texts_sample"]                # drawing text is wrapped as external data

    s = run_tool(ctx, "revit_script", {"title": "Levels", "target": "pyrevit", "template": "create_levels"})
    assert s["modifies_model"] is True and db.get(Document, s["document_id"]).category == "script"

    m = documents.create_document(db, title="Model", data=_model([("IfcWall", 0), ("IfcColumn", 2)]),
                                  filename="model.ifc", created_by="user:1")
    clash = run_tool(ctx, "bim_clash_check", {"document_id": m.id})
    assert clash["potential_clashes"] == 1
    assert db.get(Task, t.id).meta["clash_checks"][0]["potential"] == 1

    pdf = documents.create_document(db, title="Report", data=b"%PDF-1.4", filename="r.pdf", created_by="user:1")
    assert "Not a CAD/BIM file" in run_tool(ctx, "cad_analyze", {"document_id": pdf.id})["error"]


def test_marketing_agent_cannot_use_cad_tools(db):
    t = T.create_task(db, title="x", department="marketing", assigned_agent_id="linkedin-marketing-engineer")
    ctx = ToolContext(db=db, agent=db.get(Agent, "linkedin-marketing-engineer"), task=t)
    assert "not permitted" in run_tool(ctx, "cad_analyze", {"document_id": 1})["error"]


def test_cad_api_endpoints(client, ceo_headers, db):
    d = documents.create_document(db, title="Plan", data=_plan(), filename="plan.dxf", created_by="user:1")
    m = documents.create_document(db, title="Model", data=_model([("IfcWall", 0), ("IfcColumn", 2)]),
                                  filename="model.ifc", created_by="user:1")
    db.commit()
    r = client.post(f"/api/documents/{d.id}/cad-analysis", headers=ceo_headers)
    assert r.status_code == 200 and r.json()["kind"] == "dxf"
    r = client.post(f"/api/documents/{m.id}/clash-check", headers=ceo_headers)
    assert r.status_code == 200 and r.json()["potential_clashes"] == 1
    assert client.post(f"/api/documents/{d.id}/clash-check", headers=ceo_headers).status_code == 400
    assert client.post(f"/api/documents/{d.id}/cad-analysis").status_code == 401
