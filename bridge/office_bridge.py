"""AI Engineering Office — desktop bridge for AutoCAD and Revit (runs on YOUR Windows PC).

What it does
  * Every few seconds it asks the office server "is there work for AutoCAD or Revit?" (outbound only; nothing on
    this PC is opened to the network).
  * AutoCAD: talks to the AutoCAD that is already open on this PC (COM automation, needs `pywin32`).
  * Revit 2025: talks to the "OfficeBridge" pyRevit extension inside Revit (local address 127.0.0.1 only).

Safety rules built in
  * Reading and exporting never change your files: exports are made from a COPY in the output folder.
  * Changes are refused unless you switched on "Allow changes" in the office, and each one needs your approval
    in the Approval Center first.
  * Changes are always made on a copy named "<name>_AI_<date-time>"; your original file is never saved over.

Run:  py office_bridge.py            (settings in office_bridge.ini next to this file)
      py office_bridge.py --check    (test the connection and the programs, then exit)
"""
from __future__ import annotations

import configparser
import json
import mimetypes
import os
import shutil
import sys
import time
import traceback
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

VERSION = "1.0.0"
HERE = Path(__file__).resolve().parent
ACAD_UNITS = {0: "unitless", 1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m"}
AUTOCAD_ACTIONS = {"info", "list_layers", "query_entities", "areas", "export_pdf", "export_dxf", "draw"}
M_PER_UNIT = {"in": 0.0254, "ft": 0.3048, "mm": 0.001, "cm": 0.01, "m": 1.0}


# ====================================================================== settings
def load_config() -> dict:
    cfg = configparser.ConfigParser()
    path = HERE / "office_bridge.ini"
    if not path.exists():
        sys.exit("office_bridge.ini not found. Copy office_bridge.ini.example to office_bridge.ini and fill it in.")
    cfg.read(path, encoding="utf-8")
    s = cfg["office"]
    out_dir = Path(os.path.expandvars(os.path.expanduser(s.get("output_folder", "~/Documents/AI Office"))))
    out_dir.mkdir(parents=True, exist_ok=True)
    return {
        "server": s.get("server_url", "http://localhost:8000").rstrip("/"),
        "key": s.get("bridge_key", "").strip(),
        "out": out_dir,
        "poll": max(2.0, s.getfloat("poll_seconds", 3.0)),
        "revit_ports": [int(p) for p in s.get("revit_ports", "48884,48885,48886").split(",") if p.strip()],
        "autocad": s.getboolean("enable_autocad", True),
        "revit": s.getboolean("enable_revit", True),
    }


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


# ====================================================================== office server
class Office:
    def __init__(self, cfg: dict):
        self.base, self.key = cfg["server"] + "/api/bridge", cfg["key"]

    def _req(self, method: str, path: str, body: bytes | None = None, ctype: str = "application/json",
             timeout: float = 60) -> bytes:
        req = urllib.request.Request(self.base + path, data=body, method=method,
                                     headers={"X-Bridge-Key": self.key, "Content-Type": ctype})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()

    def json(self, method: str, path: str, payload: dict | None = None) -> dict:
        data = json.dumps(payload or {}, default=str).encode() if payload is not None else None
        return json.loads(self._req(method, path, data) or b"{}")

    def upload(self, cmd_id: int, path: Path) -> int:
        boundary = uuid.uuid4().hex
        head = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
                f'Content-Type: {mimetypes.guess_type(path.name)[0] or "application/octet-stream"}\r\n\r\n').encode()
        body = head + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        res = self._req("POST", f"/commands/{cmd_id}/file", body, f"multipart/form-data; boundary={boundary}", 600)
        return json.loads(res)["document_id"]

    def download(self, cmd_id: int, folder: Path) -> Path:
        req = urllib.request.Request(f"{self.base}/commands/{cmd_id}/document", headers={"X-Bridge-Key": self.key})
        with urllib.request.urlopen(req, timeout=300) as r:
            cd = r.headers.get("Content-Disposition", "")
            name = urllib.request.unquote(cd.split("''", 1)[1]) if "''" in cd else f"document_{cmd_id}"
            name = "".join(c for c in name if c not in '\\/:*?"<>|') or f"document_{cmd_id}"
            target = folder / f"{Path(name).stem}_{stamp()}{Path(name).suffix}"
            target.write_bytes(r.read())
        return target


# ====================================================================== AutoCAD (COM)
class AutoCAD:
    """Works with the AutoCAD already open on this PC. Never saves over an original drawing."""

    def __init__(self, out_dir: Path):
        self.out = out_dir

    # -- connection
    def _app(self):
        import win32com.client  # pywin32

        return win32com.client.GetActiveObject("AutoCAD.Application")

    def status(self) -> dict:
        try:
            app = self._app()
            return {"available": True, "version": str(app.Version), "documents": int(app.Documents.Count)}
        except Exception:  # noqa: BLE001
            return {"available": False}

    @staticmethod
    def _retry(fn, tries: int = 20):
        """AutoCAD rejects COM calls while it is busy (RPC_E_CALL_REJECTED); wait and retry."""
        import pywintypes

        for i in range(tries):
            try:
                return fn()
            except pywintypes.com_error as exc:  # type: ignore[attr-defined]
                if exc.hresult in (-2147418111, -2147417846) and i < tries - 1:
                    time.sleep(0.5)
                    continue
                raise

    def _doc(self):
        app = self._app()
        if app.Documents.Count == 0:
            raise RuntimeError("No drawing is open in AutoCAD.")
        return app, app.ActiveDocument

    @staticmethod
    def _pt(x: float, y: float, z: float = 0.0):
        import pythoncom
        import win32com.client

        return win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, (float(x), float(y), float(z)))

    @staticmethod
    def _pts2d(points):
        import pythoncom
        import win32com.client

        flat = [float(c) for p in points for c in (p[0], p[1])]
        return win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, flat)

    def _units(self, doc) -> str:
        return ACAD_UNITS.get(int(doc.GetVariable("INSUNITS")), "unitless")

    def _copy_of_active(self, suffix: str = ".dwg") -> tuple[Path, bool]:
        """Copy the active drawing file on disk to the output folder. Returns (copy, had_unsaved_changes)."""
        _, doc = self._doc()
        src = str(doc.FullName or "")
        if not src or not os.path.exists(src):
            raise RuntimeError("The active drawing has never been saved; save it first so a copy can be made.")
        copy = self.out / f"{Path(src).stem}_AI_{stamp()}{suffix}"
        shutil.copy2(src, copy)
        return copy, not bool(doc.Saved)

    # -- read-only actions
    def info(self, p: dict) -> dict:
        app, doc = self._doc()
        ms = doc.ModelSpace
        return {"autocad_version": str(app.Version), "open_drawings": [d.Name for d in app.Documents],
                "active": {"name": doc.Name, "path": doc.FullName, "units": self._units(doc),
                           "unsaved_changes": not bool(doc.Saved), "layers": int(doc.Layers.Count),
                           "model_space_entities": int(ms.Count), "layouts": [l.Name for l in doc.Layouts]}}

    def _entities(self, doc, layer: str | None, etype: str | None, limit: int):
        n = 0
        for e in doc.ModelSpace:
            if layer and str(e.Layer).lower() != layer.lower():
                continue
            if etype and str(e.ObjectName).lower() != etype.lower():
                continue
            yield e
            n += 1
            if n >= limit:
                return

    def list_layers(self, p: dict) -> dict:
        _, doc = self._doc()
        counts: dict[str, int] = {}
        for e in self._entities(doc, None, None, 200000):
            counts[str(e.Layer)] = counts.get(str(e.Layer), 0) + 1
        layers = [{"name": l.Name, "on": bool(l.LayerOn), "frozen": bool(l.Freeze), "locked": bool(l.Lock),
                   "color": int(l.color), "entities": counts.get(l.Name, 0)} for l in doc.Layers]
        return {"drawing": doc.Name, "units": self._units(doc), "layers": layers}

    @staticmethod
    def _measure(e) -> dict:
        d = {"handle": str(e.Handle), "type": str(e.ObjectName), "layer": str(e.Layer)}
        for attr, key in (("Length", "length"), ("Area", "area"), ("TextString", "text"), ("Radius", "radius")):
            try:
                v = getattr(e, attr)
                d[key] = round(float(v), 4) if key != "text" else str(v)[:300]
            except Exception:  # noqa: BLE001 - property not available on this entity type
                pass
        try:
            d["closed"] = bool(e.Closed)
        except Exception:  # noqa: BLE001
            pass
        return d

    def query_entities(self, p: dict) -> dict:
        _, doc = self._doc()
        limit = min(int(p.get("limit") or 500), 2000)
        ents = [self._measure(e) for e in self._entities(doc, p.get("layer"), p.get("type"), limit)]
        return {"drawing": doc.Name, "units": self._units(doc), "count": len(ents), "limit": limit, "entities": ents}

    def areas(self, p: dict) -> dict:
        _, doc = self._doc()
        units = self._units(doc)
        k = M_PER_UNIT.get(units)
        per_layer: dict[str, dict] = {}
        for e in self._entities(doc, p.get("layer"), None, 200000):
            name = str(e.ObjectName)
            closed = name in ("AcDbCircle", "AcDbHatch", "AcDbEllipse")
            if name in ("AcDbPolyline", "AcDb2dPolyline"):
                try:
                    closed = bool(e.Closed)
                except Exception:  # noqa: BLE001
                    closed = False
            if not closed:
                continue
            try:
                a = float(e.Area)
            except Exception:  # noqa: BLE001
                continue
            row = per_layer.setdefault(str(e.Layer), {"layer": str(e.Layer), "shapes": 0, "area_units2": 0.0})
            row["shapes"] += 1
            row["area_units2"] += a
        rows = sorted(per_layer.values(), key=lambda r: -r["area_units2"])
        for r in rows:
            r["area_units2"] = round(r["area_units2"], 3)
            r["area_m2"] = round(r["area_units2"] * k * k, 3) if k else None
        note = None if k else "Drawing units are not set (INSUNITS = unitless), so m² cannot be given."
        return {"drawing": doc.Name, "units": units, "closed_shapes_per_layer": rows, "note": note}

    def _open_copy(self, copy: Path, read_only: bool = False):
        app = self._app()
        return self._retry(lambda: app.Documents.Open(str(copy), read_only))

    def export_dxf(self, p: dict) -> dict:
        copy, unsaved = self._copy_of_active()
        d = self._open_copy(copy, read_only=True)
        dxf = copy.with_suffix(".dxf")
        try:
            try:
                self._retry(lambda: d.SaveAs(str(dxf), 61))   # AutoCAD 2013 DXF (readable by every tool)
            except Exception:  # noqa: BLE001
                self._retry(lambda: d.SaveAs(str(dxf), 13))   # fallback: AutoCAD 2000 DXF
        finally:
            self._retry(lambda: d.Close(False))
        copy.unlink(missing_ok=True)
        return {"files": [str(dxf)], "unsaved_changes_not_included": unsaved}

    def export_pdf(self, p: dict) -> dict:
        copy, unsaved = self._copy_of_active()
        d = self._open_copy(copy, read_only=True)
        pdf = copy.with_suffix(".pdf")
        try:
            d.SetVariable("BACKGROUNDPLOT", 0)
            if p.get("layout"):
                d.ActiveLayout = d.Layouts.Item(p["layout"])
            ok = self._retry(lambda: d.Plot.PlotToFile(str(pdf), p.get("plot_config") or "DWG To PDF.pc3"))
        finally:
            self._retry(lambda: d.Close(False))
        copy.unlink(missing_ok=True)
        if not pdf.exists():
            raise RuntimeError(f"AutoCAD did not produce a PDF (PlotToFile returned {ok}). Check the page setup.")
        return {"files": [str(pdf)], "unsaved_changes_not_included": unsaved}

    def open_document(self, p: dict, office: Office, cmd_id: int) -> dict:
        path = office.download(cmd_id, self.out)
        app = self._app()
        self._retry(lambda: app.Documents.Open(str(path)))
        return {"opened": str(path)}

    # -- modifying action (only on a copy, only after CEO approval)
    def draw(self, p: dict) -> dict:
        app = self._app()
        if p.get("new_drawing") or app.Documents.Count == 0:
            d = self._retry(lambda: app.Documents.Add())
            target = self.out / f"AI_drawing_{stamp()}.dwg"
            self._retry(lambda: d.SaveAs(str(target)))
            unsaved = False
        else:
            target, unsaved = self._copy_of_active()
            d = self._open_copy(target)
        ms = d.ModelSpace
        for spec in p.get("layers") or []:
            lay = d.Layers.Add(str(spec["name"]))
            if spec.get("color"):
                lay.color = int(spec["color"])
        made = 0
        for e in p.get("entities") or []:
            t = e.get("type")
            if t == "line":
                obj = ms.AddLine(self._pt(*e["start"][:2]), self._pt(*e["end"][:2]))
            elif t in ("polyline", "rect"):
                if t == "rect":
                    x, y = e["origin"][:2]
                    w, h = e["width"], e["height"]
                    pts, closed = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True
                else:
                    pts, closed = e["points"], bool(e.get("closed"))
                obj = ms.AddLightWeightPolyline(self._pts2d(pts))
                obj.Closed = closed
            elif t == "circle":
                obj = ms.AddCircle(self._pt(*e["center"][:2]), float(e["radius"]))
            elif t == "text":
                obj = ms.AddText(str(e["text"]), self._pt(*e["insert"][:2]), float(e.get("height") or 2.5))
            else:
                continue
            if e.get("layer"):
                d.Layers.Add(str(e["layer"]))
                obj.Layer = str(e["layer"])
            made += 1
        note = ms.AddText("AI OFFICE - PRELIMINARY - NOT FOR CONSTRUCTION", self._pt(0, -10), 2.5)
        note.Layer = "0"
        self._retry(lambda: d.Save())
        return {"saved_copy": str(target), "entities_added": made, "unsaved_changes_not_included": unsaved,
                "note": "The copy is open in AutoCAD for review. The original drawing was not changed."}


# ====================================================================== Revit (pyRevit Routes extension)
class Revit:
    """Talks to the OfficeBridge pyRevit extension running inside Revit (127.0.0.1 only)."""

    READ = {"info": ("GET", "info"), "query_elements": ("POST", "query_elements"),
            "room_schedule": ("GET", "room_schedule"), "quantities": ("POST", "quantities"),
            "warnings": ("GET", "warnings"), "export_ifc": ("POST", "export_ifc")}
    WRITE = {"create_levels", "create_sheets", "set_parameters", "run_script"}

    def __init__(self, out_dir: Path, ports: list[int]):
        self.out, self.ports, self.port = out_dir, ports, None

    def _call(self, method: str, route: str, payload: dict | None = None, timeout: float = 600) -> dict:
        port = self.port or self._find_port()
        if not port:
            raise RuntimeError("Revit is not reachable. Open Revit 2025 with a model, and make sure the pyRevit "
                               "Routes server is enabled (pyRevit → Settings → Routes).")
        data = json.dumps(payload or {}).encode() if method == "POST" else None
        req = urllib.request.Request(f"http://127.0.0.1:{port}/office-bridge/{route}", data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            res = json.loads(r.read() or b"{}")
        if isinstance(res, dict) and res.get("error"):
            raise RuntimeError(res["error"])
        return res

    def _find_port(self):
        for port in self.ports:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/office-bridge/ping", timeout=3) as r:
                    if json.loads(r.read()).get("ok"):
                        self.port = port
                        return port
            except Exception:  # noqa: BLE001
                continue
        self.port = None
        return None

    def status(self) -> dict:
        try:
            res = self._call("GET", "ping", timeout=5)
            return {"available": True, "version": res.get("revit_version"), "model": res.get("model")}
        except Exception:  # noqa: BLE001
            self.port = None
            return {"available": False}

    def run(self, action: str, p: dict, office: Office, cmd_id: int) -> dict:
        if action in self.READ:
            method, route = self.READ[action]
            if action == "export_ifc":
                p = {**p, "folder": str(self.out)}
            return self._call(method, route, p)
        if action not in self.WRITE:
            raise RuntimeError(f"Unknown Revit action {action}")
        # Always work on a copy: Revit "Save As" a copy first; the original file is left as it was on disk.
        copy = self._call("POST", "save_copy", {"folder": str(self.out), "stamp": stamp()})
        if action == "run_script":
            p = {**p, "code": office.download(cmd_id, self.out).read_text(encoding="utf-8")}
        res = self._call("POST", action, p)
        return {**res, "working_copy": copy.get("path"),
                "note": "Changes were made on the copy now open in Revit. The original model file was not changed."}


# ====================================================================== main loop
def handle(cmd: dict, office: Office, acad: AutoCAD, revit: Revit, allow_mod: bool) -> tuple[bool, dict, str | None]:
    app, action, params, cid = cmd["app"], cmd["action"], cmd.get("params") or {}, cmd["id"]
    if cmd.get("modifies") and not allow_mod:
        return False, {}, "Changes are switched off in the office settings."
    if app == "autocad":
        if action == "open_document":
            res = acad.open_document(params, office, cid)
        else:
            if action not in AUTOCAD_ACTIONS:
                return False, {}, f"Unknown AutoCAD action {action}"
            res = getattr(acad, action)(params)
    elif app == "revit":
        res = revit.run(action, params, office, cid)
    else:
        return False, {}, f"Unknown app {app}"
    docs = []
    for f in res.pop("files", []) or []:
        if f and os.path.exists(f):
            docs.append(office.upload(cid, Path(f)))
    if docs:
        res["uploaded_documents"] = docs
    return True, res, None


def main() -> None:
    cfg = load_config()
    if not cfg["key"]:
        sys.exit("bridge_key is empty in office_bridge.ini. Create a key in the office: Integrations → Desktop bridge.")
    office = Office(cfg)
    acad, revit = AutoCAD(cfg["out"]), Revit(cfg["out"], cfg["revit_ports"])
    if cfg["autocad"]:
        import pythoncom

        pythoncom.CoInitialize()

    def apps() -> dict:
        return {"autocad": acad.status() if cfg["autocad"] else {"available": False},
                "revit": revit.status() if cfg["revit"] else {"available": False}}

    if "--check" in sys.argv:
        a = apps()
        print(json.dumps(a, indent=2))
        print(json.dumps(office.json("POST", "/poll", {"apps": {k: {**v, "available": False} for k, v in a.items()},
                                                       "version": VERSION}), indent=2))
        print("Connection to the office OK.")
        return

    log(f"Office bridge {VERSION} → {cfg['server']}  (output folder: {cfg['out']}). Press Ctrl+C to stop.")
    status, last_status = apps(), 0.0
    while True:
        try:
            if time.time() - last_status > 15:
                status, last_status = apps(), time.time()
            res = office.json("POST", "/poll", {"apps": status, "version": VERSION})
            cmd = res.get("command")
            if not cmd:
                time.sleep(cfg["poll"])
                continue
            log(f"Command {cmd['id']}: {cmd['app']} {cmd['action']}")
            try:
                ok, result, err = handle(cmd, office, acad, revit, bool(res.get("allow_modifications")))
            except Exception as exc:  # noqa: BLE001 - report every failure back to the office
                ok, result, err = False, {}, f"{type(exc).__name__}: {exc}"
                traceback.print_exc()
            office.json("POST", f"/commands/{cmd['id']}/result", {"ok": ok, "result": result, "error": err})
            log(f"Command {cmd['id']}: {'done' if ok else 'failed — ' + str(err)}")
            last_status = 0.0
        except KeyboardInterrupt:
            log("Stopped.")
            return
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                sys.exit("The office rejected the bridge key. Create a new key in Integrations → Desktop bridge.")
            log(f"Office error {exc.code}; retrying in 10 s")
            time.sleep(10)
        except (urllib.error.URLError, OSError) as exc:
            log(f"Cannot reach the office ({exc}); retrying in 10 s")
            time.sleep(10)


if __name__ == "__main__":
    main()
