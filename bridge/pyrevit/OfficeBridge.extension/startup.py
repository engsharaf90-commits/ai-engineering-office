# -*- coding: utf-8 -*-
"""AI Engineering Office bridge for Revit 2025 (pyRevit extension).

Adds local HTTP routes (pyRevit Routes server, 127.0.0.1 only) that the office bridge program on this PC calls:
    http://127.0.0.1:48884/office-bridge/<route>
Read routes never change the model. Change routes refuse to run unless the open model is a copy made by
`save_copy` (its file name contains "_AI_"), so the original model file is never changed.
Written for IronPython 2.7 and CPython 3 (no f-strings).
"""
import os
import traceback

from pyrevit import routes, DB, HOST_APP

api = routes.API("office-bridge")
MAX_ROWS = 2000


# ---------------------------------------------------------------- helpers
def _eid(el_id):
    v = getattr(el_id, "Value", None)  # Revit 2024+ (Int64)
    return int(v if v is not None else el_id.IntegerValue)


def _make_id(n):
    import System
    return DB.ElementId(System.Int64(int(n)))


def _to(v, unit):
    return DB.UnitUtils.ConvertFromInternalUnits(v, getattr(DB.UnitTypeId, unit))


def _from(v, unit):
    return DB.UnitUtils.ConvertToInternalUnits(v, getattr(DB.UnitTypeId, unit))


def _safe(fn):
    """Return errors as {"error": ...} so the bridge can report them to the office."""
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:  # noqa
            return {"error": "%s: %s" % (type(exc).__name__, exc), "trace": traceback.format_exc()[-2000:]}
    wrapper.__name__ = fn.__name__
    # pyRevit passes doc/request/uiapp by argument name, so keep the original signature visible
    wrapper.__wrapped__ = fn
    return wrapper


def _data(request):
    d = getattr(request, "data", None)
    return d if isinstance(d, dict) else {}


def _need_doc(doc):
    if doc is None:
        raise Exception("No model is open in Revit.")
    return doc


def _need_copy(doc):
    _need_doc(doc)
    if "_AI_" not in (doc.PathName or ""):
        raise Exception("Refused: changes are only made on a copy saved by the office bridge.")


def _param_value(p):
    if p is None or not p.HasValue:
        return None
    st = p.StorageType
    if st == DB.StorageType.String:
        return p.AsString()
    if st == DB.StorageType.ElementId:
        return p.AsValueString()
    if st == DB.StorageType.Integer:
        return p.AsValueString() or p.AsInteger()
    return p.AsValueString()


def _category(name):
    bic = getattr(DB.BuiltInCategory, name, None)
    if bic is None:
        raise Exception("Unknown category %s (use names like OST_Walls, OST_Doors, OST_Floors)" % name)
    return bic


# ---------------------------------------------------------------- read-only routes
@api.route("/ping", methods=["GET"])
def ping(uiapp):
    uidoc = uiapp.ActiveUIDocument
    return {"ok": True, "revit_version": uiapp.Application.VersionNumber,
            "model": uidoc.Document.Title if uidoc else None}


def _info(doc):
    _need_doc(doc)
    counts = {}
    for el in DB.FilteredElementCollector(doc).WhereElementIsNotElementType():
        cat = el.Category
        if cat is not None and cat.CategoryType == DB.CategoryType.Model:
            counts[cat.Name] = counts.get(cat.Name, 0) + 1
    levels = sorted([{"name": l.Name, "elevation_m": round(_to(l.Elevation, "Meters"), 3)}
                     for l in DB.FilteredElementCollector(doc).OfClass(DB.Level)], key=lambda x: x["elevation_m"])
    return {"title": doc.Title, "path": doc.PathName, "workshared": doc.IsWorkshared, "modified": doc.IsModified,
            "revit_version": doc.Application.VersionNumber, "levels": levels,
            "phases": [p.Name for p in doc.Phases], "model_elements_per_category": counts}


@api.route("/info", methods=["GET"])
def info(doc):
    return _safe(_info)(doc)


def _query(doc, request):
    _need_doc(doc)
    d = _data(request)
    limit = min(int(d.get("limit") or 500), MAX_ROWS)
    names = d.get("parameters") or []
    rows = []
    col = DB.FilteredElementCollector(doc).OfCategory(_category(d.get("category") or "OST_Walls"))
    for el in col.WhereElementIsNotElementType():
        typ = doc.GetElement(el.GetTypeId())
        row = {"id": _eid(el.Id), "name": el.Name, "type": typ.Name if typ is not None else None}
        lvl = doc.GetElement(el.LevelId) if hasattr(el, "LevelId") else None
        row["level"] = lvl.Name if lvl is not None else None
        for n in names:
            row[n] = _param_value(el.LookupParameter(n))
        rows.append(row)
        if len(rows) >= limit:
            break
    return {"category": d.get("category"), "count": len(rows), "limit": limit, "elements": rows}


@api.route("/query_elements", methods=["POST"])
def query_elements(doc, request):
    return _safe(_query)(doc, request)


def _rooms(doc):
    _need_doc(doc)
    rows, unplaced = [], 0
    for r in DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_Rooms).WhereElementIsNotElementType():
        if not r.Area:
            unplaced += 1
            continue
        rows.append({"id": _eid(r.Id), "number": r.Number,
                     "name": r.get_Parameter(DB.BuiltInParameter.ROOM_NAME).AsString(),
                     "level": r.Level.Name if r.Level is not None else None,
                     "area_m2": round(_to(r.Area, "SquareMeters"), 2),
                     "perimeter_m": round(_to(r.Perimeter, "Meters"), 2),
                     "volume_m3": round(_to(r.Volume, "CubicMeters"), 2) if r.Volume else None})
    rows.sort(key=lambda x: (x["level"] or "", x["number"] or ""))
    return {"rooms": rows, "total_area_m2": round(sum(x["area_m2"] for x in rows), 2),
            "unplaced_or_unbounded_rooms": unplaced}


@api.route("/room_schedule", methods=["GET"])
def room_schedule(doc):
    return _safe(_rooms)(doc)


QTY = (("area_m2", DB.BuiltInParameter.HOST_AREA_COMPUTED, "SquareMeters"),
       ("volume_m3", DB.BuiltInParameter.HOST_VOLUME_COMPUTED, "CubicMeters"),
       ("length_m", DB.BuiltInParameter.CURVE_ELEM_LENGTH, "Meters"))


def _quantities(doc, request):
    _need_doc(doc)
    out = {}
    for cat in (_data(request).get("categories") or ["OST_Walls", "OST_Floors"])[:20]:
        per_type = {}
        for el in DB.FilteredElementCollector(doc).OfCategory(_category(cat)).WhereElementIsNotElementType():
            typ = doc.GetElement(el.GetTypeId())
            key = typ.Name if typ is not None else "(no type)"
            row = per_type.setdefault(key, {"type": key, "count": 0})
            row["count"] += 1
            for name, bip, unit in QTY:
                p = el.get_Parameter(bip)
                if p is not None and p.HasValue and p.StorageType == DB.StorageType.Double:
                    row[name] = round(row.get(name, 0.0) + _to(p.AsDouble(), unit), 3)
        out[cat] = sorted(per_type.values(), key=lambda r: -r["count"])
    return {"quantities": out, "note": "Values come from Revit's computed parameters; blank means not available."}


@api.route("/quantities", methods=["POST"])
def quantities(doc, request):
    return _safe(_quantities)(doc, request)


def _warnings(doc):
    _need_doc(doc)
    rows = [{"description": w.GetDescriptionText(), "elements": [_eid(i) for i in w.GetFailingElements()][:20]}
            for w in list(doc.GetWarnings())[:MAX_ROWS]]
    return {"count": len(rows), "warnings": rows}


@api.route("/warnings", methods=["GET"])
def warnings(doc):
    return _safe(_warnings)(doc)


def _export_ifc(doc, request):
    _need_doc(doc)
    import datetime
    folder = _data(request).get("folder") or os.path.expanduser("~")
    name = "%s_%s.ifc" % (doc.Title.replace(".rvt", ""), datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    opts = DB.IFCExportOptions()
    t = DB.Transaction(doc, "AI Office IFC export")
    try:
        t.Start()
        doc.Export(folder, name, opts)
    finally:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()  # nothing is kept in the model
    path = os.path.join(folder, name)
    if not os.path.exists(path):
        raise Exception("Revit did not write the IFC file")
    return {"files": [path]}


@api.route("/export_ifc", methods=["POST"])
def export_ifc(doc, request):
    return _safe(_export_ifc)(doc, request)


# ---------------------------------------------------------------- copy + change routes
def _save_copy(doc, request):
    _need_doc(doc)
    if doc.IsWorkshared:
        raise Exception("This is a workshared (central) model. Detach it first (Open → Detach from Central), "
                        "then try again; the bridge does not change central models.")
    if "_AI_" in (doc.PathName or ""):
        return {"path": doc.PathName, "already_copy": True}
    d = _data(request)
    base = (doc.Title or "model").replace(".rvt", "")
    path = os.path.join(d.get("folder") or os.path.expanduser("~"), "%s_AI_%s.rvt" % (base, d.get("stamp") or "copy"))
    opts = DB.SaveAsOptions()
    opts.OverwriteExistingFile = False
    doc.SaveAs(path, opts)
    return {"path": path, "original": "unchanged on disk"}


@api.route("/save_copy", methods=["POST"])
def save_copy(doc, request):
    return _safe(_save_copy)(doc, request)


def _create_levels(doc, request):
    _need_copy(doc)
    existing = set(l.Name for l in DB.FilteredElementCollector(doc).OfClass(DB.Level))
    made = []
    t = DB.Transaction(doc, "AI Office: create levels")
    t.Start()
    try:
        for spec in _data(request).get("levels") or []:
            if spec["name"] in existing:
                continue
            lvl = DB.Level.Create(doc, _from(float(spec["elevation_m"]), "Meters"))
            lvl.Name = spec["name"]
            made.append(spec["name"])
        t.Commit()
    except Exception:
        t.RollBack()
        raise
    doc.Save()
    return {"created_levels": made}


@api.route("/create_levels", methods=["POST"])
def create_levels(doc, request):
    return _safe(_create_levels)(doc, request)


def _create_sheets(doc, request):
    _need_copy(doc)
    d = _data(request)
    tbs = list(DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_TitleBlocks)
               .WhereElementIsElementType())
    tb = next((x for x in tbs if d.get("titleblock") and DB.Element.Name.GetValue(x) == d["titleblock"]),
              tbs[0] if tbs else None)
    numbers = set(s.SheetNumber for s in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet))
    made = []
    t = DB.Transaction(doc, "AI Office: create sheets")
    t.Start()
    try:
        for spec in d.get("sheets") or []:
            if spec["number"] in numbers:
                continue
            sh = DB.ViewSheet.Create(doc, tb.Id if tb is not None else DB.ElementId.InvalidElementId)
            sh.SheetNumber, sh.Name = spec["number"], spec["name"]
            made.append(spec["number"])
        t.Commit()
    except Exception:
        t.RollBack()
        raise
    doc.Save()
    return {"created_sheets": made, "titleblock": DB.Element.Name.GetValue(tb) if tb is not None else None}


@api.route("/create_sheets", methods=["POST"])
def create_sheets(doc, request):
    return _safe(_create_sheets)(doc, request)


def _set_parameters(doc, request):
    _need_copy(doc)
    done, skipped = [], []
    t = DB.Transaction(doc, "AI Office: set parameters")
    t.Start()
    try:
        for ch in (_data(request).get("changes") or [])[:MAX_ROWS]:
            el = doc.GetElement(_make_id(ch["element_id"]))
            p = el.LookupParameter(ch["parameter"]) if el is not None else None
            if p is None or p.IsReadOnly:
                skipped.append({"element_id": ch["element_id"], "parameter": ch["parameter"],
                                "reason": "not found or read-only"})
                continue
            v = ch["value"]
            if p.StorageType == DB.StorageType.String:
                ok = p.Set(str(v))
            elif p.StorageType == DB.StorageType.Integer:
                ok = p.Set(int(v))
            elif p.StorageType == DB.StorageType.Double:
                ok = p.SetValueString(str(v))  # value in the project's display units
            else:
                ok = False
            (done if ok else skipped).append({"element_id": ch["element_id"], "parameter": ch["parameter"]})
        t.Commit()
    except Exception:
        t.RollBack()
        raise
    doc.Save()
    return {"changed": done, "skipped": skipped}


@api.route("/set_parameters", methods=["POST"])
def set_parameters(doc, request):
    return _safe(_set_parameters)(doc, request)


class _Output(object):
    """Collects what a pyRevit script prints (there is no output window for route calls)."""
    def __init__(self):
        self.lines = []

    def print_md(self, text):
        self.lines.append(text)

    def print_table(self, table_data=None, columns=None, title=None, **kw):
        self.lines.append({"title": title, "columns": columns, "rows": table_data})

    def __getattr__(self, name):
        return lambda *a, **k: None


def _run_script(doc, request):
    _need_copy(doc)
    from pyrevit import script as _script
    out = _Output()
    original = _script.get_output
    _script.get_output = lambda: out
    ns = {"__name__": "__ai_office_script__"}
    try:
        exec(compile(_data(request).get("code") or "", "ai_office_script.py", "exec"), ns)
    finally:
        _script.get_output = original
    if doc.IsModified:
        doc.Save()
    res = ns.get("RESULT")
    return {"result": res if isinstance(res, (str, int, float, list, dict)) else str(res), "output": out.lines[:200]}


@api.route("/run_script", methods=["POST"])
def run_script(doc, request):
    return _safe(_run_script)(doc, request)
