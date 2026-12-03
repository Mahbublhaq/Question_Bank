"""Read a CSV/XLSX curriculum file and import it. All-or-nothing: if any row
is invalid, nothing is imported and the errors are returned."""
import csv
import io

from sqlalchemy import select

from app.models import CLASS_ORDER, Chapter, Subject, Topic

MAX_ROWS = 20000
REQUIRED = ("class", "medium", "subject", "chapter")
COLUMNS = ["class", "medium", "group", "subject", "version", "chapter_no", "chapter", "topic"]
MEDIUM_ALIASES = {
    "bn": "bn", "bangla": "bn", "bengali": "bn", "বাংলা": "bn", "বাংলা মাধ্যম": "bn",
    "en": "en", "english": "en", "english version": "en", "english medium": "en",
}


def _num_text(value):
    """Excel often gives 8.0 for 8."""
    value = (value or "").strip()
    try:
        f = float(value)
        if f == int(f):
            return str(int(f))
    except ValueError:
        pass
    return value


def read_table(filename, data):
    name = (filename or "").lower()
    if name.endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("CSV ফাইল UTF-8 এনকোডিংয়ে সংরক্ষণ করুন (Excel-এ 'CSV UTF-8')।")
        rows = list(csv.reader(io.StringIO(text)))
    elif name.endswith(".xlsx"):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        rows = [["" if c is None else str(c) for c in r] for r in wb.active.iter_rows(values_only=True)]
    else:
        raise ValueError("শুধু .csv বা .xlsx ফাইল দিন।")
    if not rows:
        raise ValueError("ফাইল খালি।")
    header = [h.strip().lower() for h in rows[0]]
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        raise ValueError("এই column নেই: " + ", ".join(missing))
    out = []
    for i, r in enumerate(rows[1:], start=2):
        if not any((c or "").strip() for c in r):
            continue
        out.append((i, {header[j]: ((r[j] or "").strip() if j < len(r) else "") for j in range(len(header))}))
    if len(out) > MAX_ROWS:
        raise ValueError(f"একবারে সর্বোচ্চ {MAX_ROWS}টি লাইন নেওয়া যায়।")
    return out


def import_curriculum(session, rows, default_version=""):
    errors, clean = [], []
    for ln, r in rows:
        cls = _num_text(r.get("class", "")).upper()
        medium = MEDIUM_ALIASES.get(r.get("medium", "").strip().lower())
        subject, chapter = r.get("subject", ""), r.get("chapter", "")
        topic = r.get("topic", "")
        no_text = _num_text(r.get("chapter_no", ""))
        if cls not in CLASS_ORDER:
            errors.append(f"লাইন {ln}: class ভুল ({r.get('class')!r}); KG বা 1-12 দিন")
        elif medium is None:
            errors.append(f"লাইন {ln}: medium ভুল ({r.get('medium')!r}); bn বা en দিন")
        elif not subject or not chapter:
            errors.append(f"লাইন {ln}: subject ও chapter লাগবে")
        elif no_text and not no_text.isdigit():
            errors.append(f"লাইন {ln}: chapter_no সংখ্যা হতে হবে")
        elif len(subject) > 150 or len(chapter) > 250 or len(topic) > 250:
            errors.append(f"লাইন {ln}: লেখা বেশি লম্বা")
        else:
            clean.append((cls, medium, r.get("group", "")[:40], subject,
                          (r.get("version") or default_version)[:20],
                          int(no_text) if no_text else 0, chapter, topic))
    if errors:
        return {"errors": errors[:50], "error_count": len(errors)}

    counts = {"subjects": 0, "chapters": 0, "topics": 0}
    subjects, chapters, topics = {}, {}, {}
    for cls, medium, group, sname, ver, no, cname, tname in clean:
        skey = (cls, medium, group, sname, ver)
        if skey not in subjects:
            obj = session.execute(select(Subject).where(
                Subject.class_name == cls, Subject.medium == medium, Subject.group_name == group,
                Subject.name == sname, Subject.version == ver)).scalar_one_or_none()
            if obj is None:
                obj = Subject(class_name=cls, medium=medium, group_name=group, name=sname, version=ver)
                session.add(obj)
                session.flush()
                counts["subjects"] += 1
            subjects[skey] = obj
        subj = subjects[skey]
        ckey = (subj.id, cname)
        if ckey not in chapters:
            obj = session.execute(select(Chapter).where(
                Chapter.subject_id == subj.id, Chapter.name == cname)).scalar_one_or_none()
            if obj is None:
                obj = Chapter(subject_id=subj.id, number=no, name=cname)
                session.add(obj)
                session.flush()
                counts["chapters"] += 1
            elif no and obj.number != no:
                obj.number = no
            chapters[ckey] = obj
        chap = chapters[ckey]
        if tname:
            tkey = (chap.id, tname)
            if tkey not in topics:
                exists = session.execute(select(Topic.id).where(
                    Topic.chapter_id == chap.id, Topic.name == tname)).first()
                if not exists:
                    session.add(Topic(chapter_id=chap.id, name=tname))
                    counts["topics"] += 1
                topics[tkey] = True
    return {"errors": [], "error_count": 0, **counts}


def _safe(cell):
    """Stop spreadsheet formula injection in exported files."""
    cell = "" if cell is None else str(cell)
    return "'" + cell if cell[:1] in ("=", "+", "-", "@") else cell


def export_rows(session):
    subjects = session.execute(select(Subject)).scalars().all()
    subjects.sort(key=lambda s: (CLASS_ORDER.index(s.class_name) if s.class_name in CLASS_ORDER else 99,
                                 s.medium, s.group_name, s.name))
    yield COLUMNS
    for s in subjects:
        for c in s.chapters:
            base = [s.class_name, s.medium, s.group_name, s.name, s.version, c.number or "", c.name]
            if c.topics:
                for t in c.topics:
                    yield [_safe(x) for x in base + [t.name]]
            else:
                yield [_safe(x) for x in base + [""]]
