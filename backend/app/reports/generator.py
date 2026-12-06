"""Office document generation (DOCX, XLSX, PPTX, PDF) from reusable templates in /templates.

Content model (what agents and services pass in):
    sections: [{"heading": str, "body": str (plain text / simple markdown bullets), "table": {"columns": [...], "rows": [[...]]}}]
"""
from __future__ import annotations

import io
import re
from datetime import datetime
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from app.core.config import REPO_ROOT, get_settings

TEMPLATES_DIR = REPO_ROOT / "templates"
BRAND = {"primary": (0x0F, 0x3D, 0x5C), "accent": (0xC8, 0x9B, 0x3C), "muted": (0x5B, 0x67, 0x70)}
FORMATS = {"docx", "xlsx", "pptx", "pdf"}
MIME = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "pdf": "application/pdf",
}


@lru_cache
def templates() -> dict[str, dict[str, Any]]:
    out = {}
    for p in TEMPLATES_DIR.glob("*.yaml"):
        t = yaml.safe_load(p.read_text(encoding="utf-8"))
        out[t["id"]] = t
    return out


def _now_str() -> str:
    tz = ZoneInfo(get_settings().default_timezone)
    return datetime.now(tz).strftime("%Y-%m-%d %H:%M %Z")


def _lines(body: str) -> list[tuple[str, str]]:
    """Return [(kind, text)] where kind in {'bullet','para'}."""
    out = []
    for raw in (body or "").splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        m = re.match(r"^\s*([-*•]|\d+[.)])\s+(.*)", line)
        out.append(("bullet", m.group(2)) if m else ("para", line.strip()))
    return out


def _clean(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"\1", text)


def generate(fmt: str, *, title: str, sections: list[dict[str, Any]], template: str = "general",
             subtitle: str = "", lang: str = "en", company: str = "AI ENGINEERING OFFICE") -> bytes:
    fmt = fmt.lower()
    if fmt not in FORMATS:
        raise ValueError(f"Unsupported format {fmt}")
    tpl = templates().get(template) or templates()["general"]
    meta = {"title": title, "subtitle": subtitle or tpl["name"], "generated": _now_str(), "company": company,
            "disclaimer": tpl.get("disclaimer", ""), "lang": lang, "columns": tpl.get("columns")}
    return {"docx": _docx, "xlsx": _xlsx, "pptx": _pptx, "pdf": _pdf}[fmt](meta, sections)


# ---------------------------------------------------------------- DOCX
def _docx(meta: dict, sections: list[dict]) -> bytes:
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    rtl = meta["lang"] == "ar"
    d = docx.Document()
    style = d.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)

    def para(text: str, style_name: str | None = None, bold=False, color=None, size=None, align=None):
        p = d.add_paragraph(style=style_name) if style_name else d.add_paragraph()
        run = p.add_run(_clean(text))
        run.bold = bold
        if color:
            run.font.color.rgb = RGBColor(*color)
        if size:
            run.font.size = Pt(size)
        if rtl:
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            pPr = p._p.get_or_add_pPr()
            bidi = pPr.makeelement(qn("w:bidi"), {})
            pPr.append(bidi)
            run._r.get_or_add_rPr().append(run._r.makeelement(qn("w:rtl"), {}))
        elif align:
            p.alignment = align
        return p

    para(meta["company"], bold=True, color=BRAND["accent"], size=11)
    para(meta["title"], bold=True, color=BRAND["primary"], size=22)
    para(meta["subtitle"], color=BRAND["muted"], size=12)
    para(f"Generated: {meta['generated']}", color=BRAND["muted"], size=9)
    if meta["disclaimer"]:
        para(meta["disclaimer"], bold=True, color=(0xB4, 0x23, 0x18), size=9)
    for sec in sections:
        if sec.get("heading"):
            h = d.add_heading(_clean(sec["heading"]), level=1)
            if rtl:
                h.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        for kind, text in _lines(sec.get("body", "")):
            para(text, "List Bullet" if kind == "bullet" else None)
        table = sec.get("table")
        if table and table.get("columns"):
            t = d.add_table(rows=1, cols=len(table["columns"]))
            t.style = "Light Grid Accent 1"
            for i, c in enumerate(table["columns"]):
                t.rows[0].cells[i].text = str(c)
            for row in table.get("rows", []):
                cells = t.add_row().cells
                for i, v in enumerate(row[: len(cells)]):
                    cells[i].text = "" if v is None else str(v)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- XLSX
def _xlsx(meta: dict, sections: list[dict]) -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.sheet_view.rightToLeft = meta["lang"] == "ar"
    ws["A1"] = meta["title"]
    ws["A1"].font = Font(bold=True, size=16, color="0F3D5C")
    ws["A2"] = f"{meta['subtitle']} — generated {meta['generated']}"
    if meta["disclaimer"]:
        ws["A3"] = meta["disclaimer"]
        ws["A3"].font = Font(italic=True, color="B42318")
    r = 5
    head_fill = PatternFill("solid", fgColor="0F3D5C")
    for idx, sec in enumerate(sections):
        table = sec.get("table")
        if table and table.get("columns"):
            name = re.sub(r"[\[\]:*?/\\]", "", sec.get("heading") or f"Table {idx + 1}")[:31] or f"Table {idx + 1}"
            ts = wb.create_sheet(name if name not in wb.sheetnames else f"{name[:27]}_{idx}")
            ts.sheet_view.rightToLeft = meta["lang"] == "ar"
            ts.append(table["columns"])
            for c in ts[1]:
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = head_fill
            for row in table.get("rows", []):
                ts.append(list(row))
            for col in ts.columns:
                width = max(len(str(c.value or "")) for c in col)
                ts.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 60)
            ts.freeze_panes = "A2"
        if sec.get("heading"):
            ws.cell(r, 1, sec["heading"]).font = Font(bold=True, size=12)
            r += 1
        for _, text in _lines(sec.get("body", "")):
            ws.cell(r, 1, _clean(text)).alignment = Alignment(wrap_text=True)
            r += 1
        r += 1
    ws.column_dimensions["A"].width = 110
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- PPTX
def _pptx(meta: dict, sections: list[dict]) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]

    def band(slide, color):
        from pptx.enum.shapes import MSO_SHAPE

        shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.25))
        shp.fill.solid()
        shp.fill.fore_color.rgb = RGBColor(*color)
        shp.line.fill.background()

    def text(slide, x, y, w, h, value, size=18, bold=False, color=(0x1F, 0x29, 0x33)):
        tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        first = True
        for kind, line in _lines(value) or [("para", "")]:
            p = tf.paragraphs[0] if first else tf.add_paragraph()
            first = False
            p.text = ("• " if kind == "bullet" else "") + _clean(line)
            p.font.size = Pt(size)
            p.font.bold = bold
            p.font.color.rgb = RGBColor(*color)
        return tb

    s = prs.slides.add_slide(blank)
    band(s, BRAND["primary"])
    text(s, 0.8, 0.6, 12, 0.5, meta["company"], 14, True, BRAND["accent"])
    text(s, 0.8, 2.3, 11.5, 1.5, meta["title"], 40, True, BRAND["primary"])
    text(s, 0.8, 3.9, 11.5, 0.8, meta["subtitle"], 20, False, BRAND["muted"])
    text(s, 0.8, 6.4, 11.5, 0.5, f"Generated {meta['generated']}", 11, False, BRAND["muted"])
    if meta["disclaimer"]:
        text(s, 0.8, 5.3, 11.5, 0.8, meta["disclaimer"], 11, True, (0xB4, 0x23, 0x18))

    for sec in sections:
        s = prs.slides.add_slide(blank)
        band(s, BRAND["accent"])
        text(s, 0.6, 0.45, 12, 0.8, sec.get("heading") or "", 28, True, BRAND["primary"])
        table = sec.get("table")
        top = 1.4
        if sec.get("body"):
            body_h = 2.2 if table else 5.6
            text(s, 0.6, top, 12, body_h, sec["body"], 16)
            top += body_h + 0.1
        if table and table.get("columns"):
            rows = table.get("rows", [])[:14]
            cols = table["columns"]
            gt = s.shapes.add_table(len(rows) + 1, len(cols), Inches(0.6), Inches(top), Inches(12),
                                    Inches(0.35 * (len(rows) + 1))).table
            for i, c in enumerate(cols):
                gt.cell(0, i).text = str(c)
            for ri, row in enumerate(rows, 1):
                for ci, v in enumerate(row[: len(cols)]):
                    gt.cell(ri, ci).text = "" if v is None else str(v)
            for r in gt.rows:
                for c in r.cells:
                    for p in c.text_frame.paragraphs:
                        p.font.size = Pt(11)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- PDF
_ARABIC_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "C:/Windows/Fonts/arial.ttf",
]


def _arabic_pdf_support():
    """Returns (font_name, shape_fn) when an Arabic-capable TTF and shaping libraries are available, else None."""
    import os

    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
    except ImportError:
        return None
    path = next((p for p in _ARABIC_FONT_CANDIDATES if os.path.exists(p)), None)
    if not path:
        return None
    if "OfficeArabic" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("OfficeArabic", path))
    return "OfficeArabic", lambda text: get_display(arabic_reshaper.reshape(text))


def _pdf(meta: dict, sections: list[dict]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    styles = getSampleStyleSheet()
    primary = colors.Color(*(c / 255 for c in BRAND["primary"]))
    ar = meta["lang"] == "ar"
    support = _arabic_pdf_support() if ar else None
    shape = support[1] if support else (lambda t: t)
    extra = {"fontName": support[0], "alignment": 2} if support else {}
    normal = ParagraphStyle("n", parent=styles["Normal"], **extra)
    h1 = ParagraphStyle("h1", parent=styles["Heading1"], textColor=primary, **extra)
    h3 = ParagraphStyle("h3", parent=styles["Heading3"], **extra)
    title = ParagraphStyle("t", parent=styles["Title"], textColor=primary, **({"alignment": 0} | extra))
    small = ParagraphStyle("s", parent=styles["Normal"], fontSize=8, textColor=colors.grey, **extra)
    warn = ParagraphStyle("w", parent=styles["Normal"], fontSize=8.5, textColor=colors.Color(0.7, 0.14, 0.09), **extra)

    def P(text: str, style) -> Paragraph:  # noqa: N802
        return Paragraph(escape(shape(text)), style)

    story = [P(meta["company"], small), P(meta["title"], title), P(meta["subtitle"], h3),
             Paragraph(f"Generated {escape(meta['generated'])}", small)]
    if ar and not support:
        story.append(Paragraph("Note: no Arabic font found on this server; use the DOCX/PPTX output for Arabic layout.", warn))
    if meta["disclaimer"]:
        story.append(P(meta["disclaimer"], warn))
    story.append(Spacer(1, 6 * mm))
    for sec in sections:
        if sec.get("heading"):
            story.append(P(_clean(sec["heading"]), h1))
        bullets = []
        for kind, line in _lines(sec.get("body", "")):
            if kind == "bullet" and support:  # RTL: draw the bullet on the right as part of the line
                kind, line = "text", "• " + line
            p = P(_clean(line), normal)
            if kind == "bullet":
                bullets.append(ListItem(p))
            else:
                if bullets:
                    story.append(ListFlowable(bullets, bulletType="bullet"))
                    bullets = []
                story.append(p)
        if bullets:
            story.append(ListFlowable(bullets, bulletType="bullet"))
        table = sec.get("table")
        if table and table.get("columns"):
            data = [table["columns"]] + [["" if v is None else str(v) for v in r] for r in table.get("rows", [])]
            data = [[P(str(c), small) for c in (reversed(row) if support else row)] for row in data]
            t = Table(data, repeatRows=1)
            t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), primary),
                                   ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                   ("GRID", (0, 0), (-1, -1), 0.25, colors.lightgrey)]))
            story.append(Spacer(1, 3 * mm))
            story.append(t)
        story.append(Spacer(1, 4 * mm))
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, title=meta["title"], leftMargin=18 * mm, rightMargin=18 * mm).build(story)
    return buf.getvalue()
