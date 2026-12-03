"""Editable Word (.docx) export of a teacher's questions for one exam."""
import io
import re
from datetime import datetime

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from app.models import DIFFICULTIES, MEDIUMS, QTYPES, SUBMISSION_STATUS
from app.services.latex_text import latex_to_text
from app.services.timeutil import DHAKA

FONT = "Nirmala UI"   # ships with Windows; has Bengali and Latin glyphs
_BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def clean(text):
    return _BAD_XML.sub("", text or "")


def _style_run(run, size=11, bold=False, italic=False, color=None):
    """Writes run properties in the order Word expects (Bengali needs the *Cs variants)."""
    rpr = run._element.get_or_add_rPr()
    for child in list(rpr):
        rpr.remove(child)
    fonts = OxmlElement("w:rFonts")
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(attr), FONT)
    rpr.append(fonts)
    if bold:
        rpr.append(OxmlElement("w:b")); rpr.append(OxmlElement("w:bCs"))
    if italic:
        rpr.append(OxmlElement("w:i")); rpr.append(OxmlElement("w:iCs"))
    if color:
        c = OxmlElement("w:color"); c.set(qn("w:val"), color); rpr.append(c)
    for tag in ("w:sz", "w:szCs"):
        el = OxmlElement(tag); el.set(qn("w:val"), str(int(size * 2))); rpr.append(el)


def _para(container, text="", size=11, bold=False, italic=False, color=None, align=None,
          indent_cm=0, space_after=4):
    p = container.add_paragraph()
    if align:
        p.alignment = align
    p.paragraph_format.space_after = Pt(space_after)
    if indent_cm:
        p.paragraph_format.left_indent = Cm(indent_cm)
    if text:
        _style_run(p.add_run(clean(text)), size, bold, italic, color)
    return p


def _multiline(container, text, size=11, indent_cm=0):
    for line in latex_to_text(clean(text)).split("\n"):
        _para(container, line, size, indent_cm=indent_cm, space_after=2)


def build_teacher_draft(school_name, exam, teacher_name, teacher_code, items):
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2)
    sec.top_margin = sec.bottom_margin = Cm(2)

    # banner in the page header on every page (a text banner, not a diagonal watermark)
    hp = sec.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _style_run(hp.add_run("খসড়া / DRAFT — চূড়ান্ত প্রশ্নপত্র নয়"), 10, bold=True, color="999999")

    _para(doc, school_name, 18, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=2)
    _para(doc, "প্রশ্ন জমা — খসড়া", 13, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=10)

    info = [("পরীক্ষা", exam.name),
            ("শ্রেণি", f"{exam.class_name} ({MEDIUMS.get(exam.medium, exam.medium)})"),
            ("শিক্ষক", f"{teacher_name} (ID: {teacher_code})"),
            ("তৈরির সময়", datetime.now(DHAKA).strftime("%Y-%m-%d %H:%M")),
            ("মোট প্রশ্ন", str(len(items))),
            ("মোট নম্বর", f"{sum(i['marks'] for i in items):g}")]
    table = doc.add_table(rows=0, cols=2)
    table.style = "Table Grid"
    for k, v in info:
        cells = table.add_row().cells
        for cell, text, bold in ((cells[0], k, True), (cells[1], v, False)):
            p = cell.paragraphs[0]
            _style_run(p.add_run(clean(text)), 11, bold=bold)
    _para(doc, "", space_after=8)

    if not items:
        _para(doc, "এই পরীক্ষার জন্য এখনো কোনো প্রশ্ন যোগ করা হয়নি।", 11, italic=True)

    for n, it in enumerate(items, start=1):
        where = " › ".join(x for x in (it["subject_label"], it.get("chapter_name"), it.get("topic_name")) if x)
        _para(doc, f"{n}. [{QTYPES.get(it['qtype'], it['qtype'])} · "
                   f"{DIFFICULTIES.get(it['difficulty'], it['difficulty'])} · {it['marks']:g} নম্বর]",
              11, bold=True, space_after=1)
        _para(doc, where, 9, color="777777", space_after=3)
        _multiline(doc, it["content"], 12, indent_cm=0.6)
        for o in it.get("options", []):
            _para(doc, f"{o['label']}. {latex_to_text(o['text'])}", 11, indent_cm=1.2, space_after=1)
        if it.get("answer"):
            _para(doc, "উত্তর:", 10, bold=True, indent_cm=0.6, space_after=1)
            _multiline(doc, it["answer"], 11, indent_cm=1.2)
        if it.get("explanation"):
            _para(doc, "ব্যাখ্যা:", 10, bold=True, indent_cm=0.6, space_after=1)
            _multiline(doc, it["explanation"], 11, indent_cm=1.2)
        _para(doc, f"অবস্থা: {SUBMISSION_STATUS.get(it['status'], it['status'])}", 9, italic=True,
              color="777777", indent_cm=0.6, space_after=10)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
