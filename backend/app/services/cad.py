"""Free CAD / BIM capabilities (no Autodesk subscription):

* analyse DXF (ezdxf) and DWG (converted to DXF with the free LibreDWG `dwg2dxf` or ODA File Converter if installed);
* analyse IFC exported from Revit/ArchiCAD/Tekla (ifcopenshell): storeys, element counts, spaces and quantities
  read from the model's own quantity sets — nothing is estimated;
* bounding-box clash detection between disciplines or between two IFC models (potential clashes to confirm in a
  BIM viewer);
* generate preliminary DXF drawings from a structured spec (always stamped "PRELIMINARY — NOT FOR CONSTRUCTION");
* generate pyRevit / Dynamo Python scripts for the user to review and run inside Revit (never executed here).
"""
from __future__ import annotations

import ast
import io
import json
import math
import os
import shutil
import subprocess
import tempfile
from collections import Counter, defaultdict
from typing import Any

PRELIM_STAMP = "PRELIMINARY - FOR REVIEW ONLY - NOT FOR CONSTRUCTION"
UNIT_NAMES = {0: "unitless", 1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m"}
TO_METRE = {"in": 0.0254, "ft": 0.3048, "mm": 0.001, "cm": 0.01, "m": 1.0}


class CadError(ValueError):
    pass


def kind_of(filename: str) -> str | None:
    ext = os.path.splitext(filename.lower())[1]
    return {".dxf": "dxf", ".dwg": "dwg", ".ifc": "ifc"}.get(ext)


# ============================================================================ DXF / DWG
def _dwg_to_dxf(data: bytes) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "in.dwg")
        out = os.path.join(tmp, "in.dxf")
        with open(src, "wb") as f:
            f.write(data)
        if shutil.which("dwg2dxf"):
            subprocess.run(["dwg2dxf", "-y", "-o", out, src], capture_output=True, timeout=120)
        else:
            oda = shutil.which("ODAFileConverter")
            if oda:
                outdir = os.path.join(tmp, "out")
                os.mkdir(outdir)
                subprocess.run([oda, tmp, outdir, "ACAD2018", "DXF", "0", "1", "in.dwg"], capture_output=True, timeout=180)
                out = os.path.join(outdir, "in.dxf")
        if not os.path.exists(out):
            raise CadError("DWG files need a free converter on the server (LibreDWG 'dwg2dxf' or ODA File Converter). "
                           "Alternatively save the drawing as DXF in AutoCAD (SAVEAS → DXF) and upload that.")
        with open(out, "rb") as f:
            return f.read()


def _read_dxf(data: bytes):
    import ezdxf
    from ezdxf import recover

    with tempfile.NamedTemporaryFile(suffix=".dxf", delete=False) as f:
        f.write(data)
        path = f.name
    try:
        doc, _auditor = recover.readfile(path)
    except Exception as exc:  # noqa: BLE001
        raise CadError(f"Could not read DXF: {exc}") from exc
    finally:
        os.unlink(path)
    return doc


def _poly_area(pts: list[tuple[float, float]]) -> float:
    s = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2


def _poly_length(pts: list[tuple[float, float]], closed: bool) -> float:
    n = len(pts)
    segs = range(n if closed else n - 1)
    return sum(math.dist(pts[i], pts[(i + 1) % n]) for i in segs)


def analyze_dxf(data: bytes) -> dict[str, Any]:
    doc = _read_dxf(data)
    msp = doc.modelspace()
    units = UNIT_NAMES.get(doc.header.get("$INSUNITS", 0), "unknown")
    k = TO_METRE.get(units)
    per_layer: dict[str, dict[str, Any]] = defaultdict(lambda: {"entities": Counter(), "length": 0.0, "closed_areas": [],
                                                                "circle_areas": 0.0})
    blocks: Counter = Counter()
    texts: list[str] = []
    dims = 0
    bulge_note = False
    for e in msp:
        t = e.dxftype()
        layer = e.dxf.get("layer", "0")
        L = per_layer[layer]
        L["entities"][t] += 1
        if t == "LINE":
            L["length"] += math.dist(tuple(e.dxf.start)[:2], tuple(e.dxf.end)[:2])
        elif t == "LWPOLYLINE":
            pts = [(p[0], p[1]) for p in e.get_points("xy")]
            if any(abs(b) > 1e-9 for *_, b in e.get_points("xyb")):
                bulge_note = True
            closed = e.closed or (len(pts) > 2 and math.dist(pts[0], pts[-1]) < 1e-9)
            if len(pts) > 1:
                L["length"] += _poly_length(pts, closed)
            if closed and len(pts) > 2:
                L["closed_areas"].append(_poly_area(pts))
        elif t == "POLYLINE" and not e.is_3d_polyline:
            pts = [(v.dxf.location[0], v.dxf.location[1]) for v in e.vertices]
            if len(pts) > 1:
                L["length"] += _poly_length(pts, e.is_closed)
            if e.is_closed and len(pts) > 2:
                L["closed_areas"].append(_poly_area(pts))
        elif t == "CIRCLE":
            r = e.dxf.radius
            L["length"] += 2 * math.pi * r
            L["circle_areas"] += math.pi * r * r
        elif t == "ARC":
            span = (e.dxf.end_angle - e.dxf.start_angle) % 360
            L["length"] += math.radians(span) * e.dxf.radius
        elif t == "INSERT":
            blocks[e.dxf.name] += 1
        elif t in ("TEXT", "MTEXT"):
            if len(texts) < 300:
                texts.append(e.plain_text() if t == "MTEXT" else e.dxf.text)
        elif t == "DIMENSION":
            dims += 1

    def area_out(v: float) -> dict[str, Any]:
        return {"drawing_units2": round(float(v), 3), "m2": round(float(v) * k * k, 3) if k else None}

    layers = []
    for name, L in sorted(per_layer.items()):
        total_area = sum(L["closed_areas"])
        layers.append({
            "layer": name, "entities": dict(L["entities"]), "total_length": round(float(L["length"]), 3),
            "total_length_m": round(float(L["length"]) * k, 3) if k else None,
            "closed_shapes": len(L["closed_areas"]), "closed_area": area_out(total_area),
            "largest_closed_areas_m2": [round(float(a) * k * k, 3) if k else round(float(a), 3) for a in sorted(L["closed_areas"], reverse=True)[:10]],
        })
    try:
        from ezdxf import bbox

        ext = bbox.extents(msp)
        extents = {"min": [round(float(c), 3) for c in ext.extmin], "max": [round(float(c), 3) for c in ext.extmax]} if ext.has_data else None
    except Exception:  # noqa: BLE001
        extents = None
    notes = ["Areas are computed from closed polylines on each layer; check that room/area boundaries are drawn as closed "
             "polylines on a dedicated layer before relying on them."]
    if bulge_note:
        notes.append("Some polylines contain arcs (bulges); their areas/lengths are approximated by straight segments.")
    if not k:
        notes.append("The drawing has no metric/imperial unit set ($INSUNITS); values are in drawing units only.")
    return {"format": "dxf", "dxf_version": doc.dxfversion, "units": units, "extents": extents,
            "layer_count": len(doc.layers), "layers": layers, "blocks": dict(blocks.most_common(50)),
            "dimension_count": dims, "texts_sample": texts[:100], "notes": notes}


def analyze_dwg(data: bytes) -> dict[str, Any]:
    out = analyze_dxf(_dwg_to_dxf(data))
    out["format"] = "dwg (converted to dxf)"
    return out


# ============================================================================ IFC
def _open_ifc(data: bytes):
    import ifcopenshell

    with tempfile.NamedTemporaryFile(suffix=".ifc", delete=False) as f:
        f.write(data)
        path = f.name
    try:
        return ifcopenshell.open(path)
    except Exception as exc:  # noqa: BLE001
        raise CadError(f"Could not read IFC: {exc}") from exc
    finally:
        os.unlink(path)


QTY_KEYS = {
    "IfcWall": ["Length", "Height", "NetSideArea", "GrossSideArea", "NetVolume", "GrossVolume"],
    "IfcSlab": ["NetArea", "GrossArea", "NetVolume", "GrossVolume", "Width"],
    "IfcColumn": ["Length", "NetVolume", "GrossVolume"],
    "IfcBeam": ["Length", "NetVolume", "GrossVolume"],
    "IfcFooting": ["NetVolume", "GrossVolume"],
    "IfcCovering": ["NetArea", "GrossArea"],
    "IfcRoof": ["NetArea", "GrossArea"],
    "IfcDoor": ["Width", "Height", "Area"],
    "IfcWindow": ["Width", "Height", "Area"],
    "IfcPipeSegment": ["Length"],
    "IfcDuctSegment": ["Length", "GrossCrossSectionArea"],
    "IfcCableCarrierSegment": ["Length"],
}


def _qtys(el) -> dict[str, float]:
    import ifcopenshell.util.element as ue

    out: dict[str, float] = {}
    for _name, props in ue.get_psets(el, qtos_only=True).items():
        for k, v in props.items():
            if isinstance(v, (int, float)) and k != "id":
                out.setdefault(k, float(v))
    return out


def analyze_ifc(data: bytes) -> dict[str, Any]:
    import ifcopenshell.util.element as ue

    f = _open_ifc(data)
    project = f.by_type("IfcProject")
    storeys = sorted(({"name": s.Name, "elevation": getattr(s, "Elevation", None)} for s in f.by_type("IfcBuildingStorey")),
                     key=lambda s: (s["elevation"] is None, s["elevation"] or 0))
    counts = Counter(p.is_a() for p in f.by_type("IfcProduct") if not p.is_a("IfcOpeningElement")
                     and not p.is_a("IfcSpatialStructureElement") and not p.is_a("IfcSpatialElement"))
    spaces = []
    for sp in f.by_type("IfcSpace"):
        q = _qtys(sp)
        container = ue.get_aggregate(sp) or ue.get_container(sp)
        spaces.append({"name": sp.Name, "long_name": getattr(sp, "LongName", None),
                       "storey": getattr(container, "Name", None),
                       "net_floor_area": q.get("NetFloorArea"), "gross_floor_area": q.get("GrossFloorArea"),
                       "height": q.get("Height") or q.get("FinishCeilingHeight")})
    quantities = {}
    missing = {}
    for cls, keys in QTY_KEYS.items():
        els = f.by_type(cls)
        if not els:
            continue
        totals: dict[str, float] = defaultdict(float)
        without = 0
        by_type: Counter = Counter()
        for el in els:
            q = _qtys(el)
            t = ue.get_type(el)
            by_type[getattr(t, "Name", None) or "(no type)"] += 1
            found = False
            for key in keys:
                if key in q:
                    totals[key] += q[key]
                    found = True
            without += 0 if found else 1
        quantities[cls] = {"count": len(els), "totals": {k: round(v, 3) for k, v in totals.items()},
                           "by_type": dict(by_type.most_common(30))}
        if without:
            missing[cls] = without
    unit = None
    try:
        import ifcopenshell.util.unit as uu

        unit = uu.get_project_unit(f, "LENGTHUNIT")
        unit = f"{getattr(unit, 'Prefix', '') or ''}{getattr(unit, 'Name', '')}".lower() if unit else None
    except Exception:  # noqa: BLE001
        pass
    notes = ["Quantities are read from the model's own IFC quantity sets (Qto_*). Elements without quantity sets are "
             "listed under 'elements_without_quantities' and are NOT estimated. In Revit, enable 'Export base quantities' "
             "in the IFC export settings."]
    return {"format": "ifc", "schema": f.schema, "project": project[0].Name if project else None, "length_unit": unit,
            "storeys": storeys, "element_counts": dict(counts.most_common()), "spaces": spaces[:500],
            "space_count": len(spaces), "quantities": quantities, "elements_without_quantities": missing, "notes": notes}


# ---------------------------------------------------------------------------- clash detection
DISCIPLINE = [
    ("structure", ("IfcBeam", "IfcColumn", "IfcSlab", "IfcFooting", "IfcMember", "IfcPile", "IfcPlate")),
    ("mep", ("IfcDistributionElement",)),
    ("architecture", ("IfcWall", "IfcDoor", "IfcWindow", "IfcStair", "IfcRamp", "IfcRoof", "IfcCovering", "IfcRailing",
                      "IfcCurtainWall", "IfcFurnishingElement")),
]


def _discipline(el) -> str | None:
    for name, classes in DISCIPLINE:
        if any(el.is_a(c) for c in classes):
            return name
    return None


def _bboxes(f, limit: int) -> list[tuple[Any, tuple[float, ...]]]:
    import ifcopenshell.geom
    import numpy as np

    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    els = [e for e in f.by_type("IfcElement") if not e.is_a("IfcOpeningElement") and _discipline(e)][:limit]
    if not els:
        return []
    out = []
    it = ifcopenshell.geom.iterator(settings, f, max(1, (os.cpu_count() or 2) - 1), include=els)
    if it.initialize():
        while True:
            shape = it.get()
            v = np.array(shape.geometry.verts).reshape(-1, 3)
            if len(v):
                out.append((f.by_id(shape.id), tuple(float(x) for x in (*v.min(axis=0), *v.max(axis=0)))))
            if not it.next():
                break
    return out


def _overlap(a, b, tol: float) -> float:
    dx = min(a[3], b[3]) - max(a[0], b[0])
    dy = min(a[4], b[4]) - max(a[1], b[1])
    dz = min(a[5], b[5]) - max(a[2], b[2])
    if dx > tol and dy > tol and dz > tol:
        return dx * dy * dz
    return 0.0


def _related(a, b) -> bool:
    """Skip host/hosted pairs (e.g. a door or window filling an opening in a wall) and self-comparisons."""
    if a.id() == b.id():
        return True
    for x, y in ((a, b), (b, a)):
        for rel in getattr(x, "FillsVoids", None) or []:
            for v in getattr(rel.RelatingOpeningElement, "VoidsElements", None) or []:
                if v.RelatingBuildingElement == y:
                    return True
    return False


def clash_check(data_a: bytes, data_b: bytes | None = None, tolerance_m: float = 0.01, limit: int = 4000,
                max_results: int = 300) -> dict[str, Any]:
    """Bounding-box clash detection. Single model: between disciplines (structure × MEP, architecture × MEP,
    structure × architecture). Two models: every element of A against every element of B."""
    fa = _open_ifc(data_a)
    A = _bboxes(fa, limit)
    if data_b is not None:
        fb = _open_ifc(data_b)
        B = _bboxes(fb, limit)
        pairs_from = [(A, B, "model A × model B")]
    else:
        groups: dict[str, list] = defaultdict(list)
        for el, bb in A:
            groups[_discipline(el)].append((el, bb))
        pairs_from = [(groups[x], groups[y], f"{x} × {y}") for x, y in
                      (("structure", "mep"), ("architecture", "mep"), ("structure", "architecture")) if groups[x] and groups[y]]
    clashes = []
    for left, right, label in pairs_from:
        right_sorted = sorted(right, key=lambda r: r[1][0])
        xs = [r[1][0] for r in right_sorted]
        import bisect

        for el, bb in left:
            hi = bisect.bisect_right(xs, bb[3])
            for el2, bb2 in right_sorted[:hi]:
                if bb2[3] < bb[0]:
                    continue
                vol = _overlap(bb, bb2, tolerance_m)
                if vol and (data_b is not None or not _related(el, el2)):
                    clashes.append({"between": label, "a": {"id": el.GlobalId, "class": el.is_a(), "name": el.Name},
                                    "b": {"id": el2.GlobalId, "class": el2.is_a(), "name": el2.Name},
                                    "overlap_m3_bbox": round(vol, 4)})
    clashes.sort(key=lambda c: -c["overlap_m3_bbox"])
    return {"method": "axis-aligned bounding boxes", "tolerance_m": tolerance_m, "elements_checked": len(A),
            "potential_clashes": len(clashes), "clashes": clashes[:max_results],
            "notes": ["Bounding-box clashes are POTENTIAL clashes (boxes can overlap where the solids do not, e.g. "
                      "diagonal or curved elements). Confirm each in a BIM viewer/Navisworks before issuing to the team.",
                      "Element ids are IFC GlobalIds; in Revit use 'Select by ID' with the IFC GUID parameter."]}


# ============================================================================ DXF generation
def generate_dxf(spec: dict[str, Any], *, title: str) -> bytes:
    """spec = {units: m|mm, layers:[{name,color}], entities:[...], rooms:[...], title_block:{project, drawn_by, scale}}
    entity types: line{start,end}, polyline{points,closed}, rect{origin,width,height}, circle{center,radius},
    text{insert,text,height}, dimension{p1,p2,offset}. rooms: {name, origin, width, height} → outline + label + area."""
    import ezdxf
    from ezdxf.enums import TextEntityAlignment

    units = spec.get("units", "m")
    doc = ezdxf.new("R2018", setup=True)
    doc.header["$INSUNITS"] = {"mm": 4, "cm": 5, "m": 6}.get(units, 6)
    k = TO_METRE.get(units, 1.0)
    msp = doc.modelspace()
    for layer in spec.get("layers", []):
        if layer.get("name") and layer["name"] not in doc.layers:
            doc.layers.add(layer["name"], color=int(layer.get("color", 7)))
    for name, color in (("A-ROOM", 3), ("A-ROOM-TEXT", 2), ("A-DIMS", 1), ("TITLE", 7)):
        if name not in doc.layers:
            doc.layers.add(name, color=color)

    def lay(e, default="0"):
        name = e.get("layer") or default
        if name not in doc.layers:
            doc.layers.add(name)
        return {"layer": name}

    text_h = float(spec.get("text_height", 0.25 if units == "m" else 250 if units == "mm" else 25))
    for e in spec.get("entities", []):
        t = e.get("type")
        if t == "line":
            msp.add_line(e["start"], e["end"], dxfattribs=lay(e))
        elif t == "polyline":
            msp.add_lwpolyline(e["points"], close=bool(e.get("closed")), dxfattribs=lay(e))
        elif t == "rect":
            x, y = e["origin"]
            w, h = e["width"], e["height"]
            msp.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True, dxfattribs=lay(e))
        elif t == "circle":
            msp.add_circle(e["center"], e["radius"], dxfattribs=lay(e))
        elif t == "text":
            msp.add_text(str(e["text"]), height=float(e.get("height", text_h)), dxfattribs=lay(e)).set_placement(e["insert"])
        elif t == "dimension":
            d = msp.add_aligned_dim(p1=e["p1"], p2=e["p2"], distance=float(e.get("offset", text_h * 3)),
                                    dxfattribs=lay(e, "A-DIMS"))
            d.render()
        else:
            raise CadError(f"Unknown entity type: {t}")
    for r in spec.get("rooms", []):
        x, y = r["origin"]
        w, h = r["width"], r["height"]
        msp.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True, dxfattribs={"layer": r.get("layer", "A-ROOM")})
        area_m2 = w * h * k * k
        msp.add_text(str(r.get("name", "")), height=text_h, dxfattribs={"layer": "A-ROOM-TEXT"}).set_placement(
            (x + w / 2, y + h / 2 + text_h * 0.8), align=TextEntityAlignment.MIDDLE_CENTER)
        msp.add_text(f"{area_m2:.2f} m2", height=text_h * 0.8, dxfattribs={"layer": "A-ROOM-TEXT"}).set_placement(
            (x + w / 2, y + h / 2 - text_h * 0.8), align=TextEntityAlignment.MIDDLE_CENTER)
    # Title block text at the drawing's lower-left, below the extents.
    from ezdxf import bbox

    ext = bbox.extents(msp)
    x0, y0 = (ext.extmin[0], ext.extmin[1]) if ext.has_data else (0, 0)
    tb = spec.get("title_block", {})
    lines = [title, tb.get("project", ""), f"Scale: {tb.get('scale', 'NTS')}   Units: {units}",
             f"Drawn by: {tb.get('drawn_by', 'AI Engineering Office')}", PRELIM_STAMP]
    for i, line in enumerate(x for x in lines if x):
        msp.add_text(line, height=text_h * (1.4 if i == 0 else 1), dxfattribs={"layer": "TITLE"}).set_placement(
            (x0, y0 - text_h * 3 * (i + 1)))
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode("utf-8")


# ============================================================================ Revit scripts
_HEADER = '''# -*- coding: utf-8 -*-
# {title}
# Generated by AI ENGINEERING OFFICE ({who}) for {target}.
# REVIEW BEFORE RUNNING. Run on a copy of the model first. This script is never executed automatically.
# Parameters: {params}
'''

_PYREVIT_PRE = '''import json
from pyrevit import revit, DB, forms, script
doc = revit.doc
output = script.get_output()
PARAMS = json.loads({params_literal})
'''
_DYNAMO_PRE = '''import clr
clr.AddReference("RevitAPI")
clr.AddReference("RevitServices")
import Autodesk.Revit.DB as DB
from RevitServices.Persistence import DocumentManager
from RevitServices.Transactions import TransactionManager
import json
doc = DocumentManager.Instance.CurrentDBDocument
PARAMS = json.loads({params_literal})
'''

# Bodies are written to run in both IronPython 2.7 and CPython 3 (no f-strings).
TEMPLATES: dict[str, dict[str, Any]] = {
    "export_room_schedule": {
        "description": "Export all placed rooms (number, name, level, area m2) to CSV.",
        "params": {"csv_path": "C:/temp/rooms.csv"},
        "writes_model": False,
        "body": '''
import io
FT2_TO_M2 = 0.09290304
rows = []
for r in DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_Rooms).WhereElementIsNotElementType():
    if r.Area <= 0:
        continue
    lvl = doc.GetElement(r.LevelId)
    name = r.get_Parameter(DB.BuiltInParameter.ROOM_NAME).AsString()
    rows.append([r.Number, name, lvl.Name if lvl else "", round(r.Area * FT2_TO_M2, 2)])
with io.open(PARAMS["csv_path"], "w", encoding="utf-8") as f:
    f.write(u"Number,Name,Level,Area_m2\\n")
    for row in rows:
        f.write(u",".join([u'"%s"' % c for c in row]) + u"\\n")
RESULT = "%d rooms exported to %s" % (len(rows), PARAMS["csv_path"])
''',
    },
    "export_quantities": {
        "description": "Export walls, floors, columns and structural framing by type with count, area (m2) and volume (m3).",
        "params": {"csv_path": "C:/temp/quantities.csv"},
        "writes_model": False,
        "body": '''
import io
FT2_TO_M2 = 0.09290304
FT3_TO_M3 = 0.0283168466
cats = [("Walls", DB.BuiltInCategory.OST_Walls), ("Floors", DB.BuiltInCategory.OST_Floors),
        ("Columns", DB.BuiltInCategory.OST_StructuralColumns), ("Framing", DB.BuiltInCategory.OST_StructuralFraming)]
totals = {}
for label, bic in cats:
    for el in DB.FilteredElementCollector(doc).OfCategory(bic).WhereElementIsNotElementType():
        t = doc.GetElement(el.GetTypeId())
        key = (label, t.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM).AsString() if t else "?")
        area = el.get_Parameter(DB.BuiltInParameter.HOST_AREA_COMPUTED)
        vol = el.get_Parameter(DB.BuiltInParameter.HOST_VOLUME_COMPUTED)
        c, a, v = totals.get(key, (0, 0.0, 0.0))
        totals[key] = (c + 1, a + (area.AsDouble() * FT2_TO_M2 if area else 0.0), v + (vol.AsDouble() * FT3_TO_M3 if vol else 0.0))
with io.open(PARAMS["csv_path"], "w", encoding="utf-8") as f:
    f.write(u"Category,Type,Count,Area_m2,Volume_m3\\n")
    for (label, tname), (c, a, v) in sorted(totals.items()):
        f.write(u'"%s","%s",%d,%.2f,%.3f\\n' % (label, tname, c, a, v))
RESULT = "%d type rows exported to %s" % (len(totals), PARAMS["csv_path"])
''',
    },
    "create_levels": {
        "description": "Create levels from a list of {name, elevation_m}. Skips names that already exist.",
        "params": {"levels": [{"name": "Level 1", "elevation_m": 0.0}, {"name": "Level 2", "elevation_m": 3.5}]},
        "writes_model": True,
        "body": '''
M_TO_FT = 1 / 0.3048
existing = set(l.Name for l in DB.FilteredElementCollector(doc).OfClass(DB.Level))
created = []
__TX_START__
for spec in PARAMS["levels"]:
    if spec["name"] in existing:
        continue
    lvl = DB.Level.Create(doc, spec["elevation_m"] * M_TO_FT)
    lvl.Name = spec["name"]
    created.append(spec["name"])
__TX_END__
RESULT = "Created levels: %s" % ", ".join(created)
''',
    },
    "create_sheets": {
        "description": "Create sheets from a list of {number, name} using a title block family type name.",
        "params": {"titleblock": "A1 metric", "sheets": [{"number": "A-101", "name": "Ground Floor Plan"}]},
        "writes_model": True,
        "body": '''
tb = None
for s in DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_TitleBlocks).WhereElementIsElementType():
    if s.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM).AsString() == PARAMS["titleblock"]:
        tb = s
if tb is None:
    raise Exception("Title block type not found: %s" % PARAMS["titleblock"])
existing = set(s.SheetNumber for s in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet))
created = []
__TX_START__
for spec in PARAMS["sheets"]:
    if spec["number"] in existing:
        continue
    sheet = DB.ViewSheet.Create(doc, tb.Id)
    sheet.SheetNumber = spec["number"]
    sheet.Name = spec["name"]
    created.append(spec["number"])
__TX_END__
RESULT = "Created sheets: %s" % ", ".join(created)
''',
    },
    "rename_views": {
        "description": "Add a prefix to the names of floor plan views (dry_run=true only lists the changes).",
        "params": {"prefix": "ARC-", "dry_run": True},
        "writes_model": True,
        "body": '''
views = [v for v in DB.FilteredElementCollector(doc).OfClass(DB.ViewPlan) if not v.IsTemplate and not v.Name.startswith(PARAMS["prefix"])]
changes = [(v.Name, PARAMS["prefix"] + v.Name) for v in views]
if not PARAMS.get("dry_run", True):
    __TX_START__
    for v in views:
        v.Name = PARAMS["prefix"] + v.Name
    __TX_END__
RESULT = "%d views %s" % (len(changes), "would be renamed (dry run)" if PARAMS.get("dry_run", True) else "renamed")
''',
    },
    "model_warnings": {
        "description": "List the model's warnings (description and element ids) to a CSV for QA/QC.",
        "params": {"csv_path": "C:/temp/warnings.csv"},
        "writes_model": False,
        "body": '''
import io
ws = doc.GetWarnings()
with io.open(PARAMS["csv_path"], "w", encoding="utf-8") as f:
    f.write(u"Warning,ElementIds\\n")
    for w in ws:
        ids = " ".join([str(i.IntegerValue if hasattr(i, "IntegerValue") else i.Value) for i in w.GetFailingElements()])
        f.write(u'"%s","%s"\\n' % (w.GetDescriptionText().replace('"', "'"), ids))
RESULT = "%d warnings exported to %s" % (len(ws), PARAMS["csv_path"])
''',
    },
}


def _indent_tx(body: str, target: str, title: str) -> str:
    lines = body.split("\n")
    out = []
    depth = None
    for line in lines:
        stripped = line.strip()
        ind = line[: len(line) - len(line.lstrip())]
        if stripped == "__TX_START__":
            if target == "pyrevit":
                out.append(f'{ind}with revit.Transaction("{title[:60]}"):')
            else:
                out.append(f"{ind}TransactionManager.Instance.EnsureInTransaction(doc)")
                out.append(f"{ind}if True:")
            depth = ind
            continue
        if stripped == "__TX_END__":
            if target == "dynamo":
                out.append(f"{ind}TransactionManager.Instance.TransactionTaskDone()")
            depth = None
            continue
        out.append(line if depth is None else "    " + line)
    return "\n".join(out)


def revit_script(*, target: str, template: str | None, params: dict[str, Any] | None, custom_code: str | None,
                 title: str, author: str) -> tuple[str, str]:
    """Returns (filename, code). target: pyrevit | dynamo. Code is syntax-checked, never executed."""
    if target not in ("pyrevit", "dynamo"):
        raise CadError("target must be 'pyrevit' or 'dynamo'")
    if template:
        if template not in TEMPLATES:
            raise CadError(f"Unknown template. Available: {', '.join(TEMPLATES)}")
        tpl = TEMPLATES[template]
        merged = {**tpl["params"], **(params or {})}
        body = _indent_tx(tpl["body"], target, title)
    elif custom_code:
        merged = params or {}
        body = custom_code.strip("\n")
        body = _indent_tx(body, target, title)
    else:
        raise CadError("Give a template name or custom_code")
    params_json = json.dumps(merged, ensure_ascii=False)
    pre = (_PYREVIT_PRE if target == "pyrevit" else _DYNAMO_PRE).format(params_literal=repr(json.dumps(merged)))
    post = '\noutput.print_md("**%s**" % RESULT)\n' if target == "pyrevit" else "\nOUT = RESULT\n"
    code = _HEADER.format(title=title, who=author, target="pyRevit (script.py)" if target == "pyrevit"
                          else "Dynamo Python Script node", params=params_json) + pre + body + post
    try:
        ast.parse(code)
    except SyntaxError as exc:
        raise CadError(f"Generated script has a syntax error at line {exc.lineno}: {exc.msg}") from exc
    slug = "".join(c if c.isalnum() else "_" for c in title)[:60].strip("_") or "revit_script"
    return f"{slug}_{target}.py", code
