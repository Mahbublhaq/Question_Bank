"""Word (.docx) files for a question paper: the paper itself and the confidential source report."""
import io
from datetime import datetime

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm

from app.services.docx_export import _multiline, _para, _style_run, clean
from app.services.latex_text import latex_to_text
from app.services.paper_service import bn
from app.services.timeutil import DHAKA


def _doc():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(1.8)
    sec.top_margin = sec.bottom_margin = Cm(1.6)
    return doc, sec


def _banner(sec, text):
    p = sec.header.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _style_run(p.add_run(text), 10, bold=True, color="999999")


def build_paper_docx(view, draft=True):
    """view: dict from papers.routes.sheet_view (header fields + sections)."""
    doc, sec = _doc()
    if draft:
        _banner(sec, "খসড়া / DRAFT — চূড়ান্ত প্রশ্নপত্র নয়")
    _para(doc, view["school_name"], 18, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=2)
    _para(doc, view["title"], 14, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
    table = doc.add_table(rows=2, cols=2)
    cells = [(f"শ্রেণি: {view['class_label']}", f"পূর্ণমান: {view['full_marks']}"),
             (f"বিষয়: {view['subject']}", f"সময়: {view['duration'] or '—'}")]
    for r, (left, right) in enumerate(cells):
        for c, text in enumerate((left, right)):
            p = table.rows[r].cells[c].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if c else WD_ALIGN_PARAGRAPH.LEFT
            _style_run(p.add_run(clean(text)), 12, bold=True)
    if view["instructions"]:
        _para(doc, "", space_after=2)
        _multiline(doc, view["instructions"], 11)
    _para(doc, "", space_after=4)

    for s in view["sections"]:
        p = _para(doc, "", space_after=4)
        _style_run(p.add_run(f"{s['no']} {s['title']}"), 13, bold=True)
        _style_run(p.add_run(f"        {s['formula']}"), 11, bold=True)
        for row in s["rows"]:
            it = row["item"]
            if it.stimulus:
                box = doc.add_table(rows=1, cols=1)
                box.style = "Table Grid"
                cell = box.rows[0].cells[0]
                for line in latex_to_text(clean(it.stimulus)).split("\n"):
                    _style_run(cell.add_paragraph().add_run(line), 11)
            lines = latex_to_text(clean(it.content)).split("\n")
            p = _para(doc, "", space_after=2, indent_cm=0.2)
            _style_run(p.add_run(f"{row['label']} "), 12, bold=True)
            _style_run(p.add_run(lines[0] + f"   [{bn(it.marks)}]"), 12)
            for line in lines[1:]:
                _para(doc, line, 12, indent_cm=1.0, space_after=1)
            if row["options"]:
                _para(doc, "     ".join(f"{o['label']}) {latex_to_text(clean(o['text']))}" for o in row["options"]),
                      11, indent_cm=1.0, space_after=6)
            else:
                _para(doc, "", space_after=4)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_source_report(view, rows):
    """Who wrote each question. Internal use only: never given to students."""
    doc, sec = _doc()
    _banner(sec, "গোপনীয় — শুধু অভ্যন্তরীণ ব্যবহারের জন্য")
    _para(doc, view["school_name"], 16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=2)
    _para(doc, f"প্রশ্নের উৎস প্রতিবেদন — {view['title']} — {view['subject']} ({view['class_label']})", 12, bold=True,
          align=WD_ALIGN_PARAGRAPH.CENTER, space_after=2)
    _para(doc, "তৈরি: " + datetime.now(DHAKA).strftime("%Y-%m-%d %H:%M"), 10, color="777777",
          align=WD_ALIGN_PARAGRAPH.CENTER, space_after=8)
    table = doc.add_table(rows=1, cols=5)
    table.style = "Table Grid"
    for cell, head in zip(table.rows[0].cells, ("বিভাগ / নং", "প্রশ্ন (শুরু)", "শিক্ষক", "ID", "নম্বর")):
        _style_run(cell.paragraphs[0].add_run(head), 10, bold=True)
    for r in rows:
        cells = table.add_row().cells
        for cell, text in zip(cells, (r["where"], latex_to_text(clean(r["text"]))[:70], r["teacher"] or "হাতে লেখা / AI",
                                      r["code"] or "—", r["marks"])):
            _style_run(cell.paragraphs[0].add_run(text), 10)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
