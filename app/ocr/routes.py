from flask import abort, current_app, flash, g, redirect, render_template, request, url_for
from sqlalchemy import select

from app.auth import permission_required
from app.db import db_manager
from app.models import Exam, Question, Submission
from app.ocr import bp
from app.questions.routes import _form_context
from app.services import ocr_service, ocr_usage
from app.services.assignments import allowed_subject_ids
from app.services.audit import audit
from app.services.question_service import LABELS, add_version, apply_data, parse_form
from app.services.submission_service import exam_accepts

PERM = "questions.create"
MAX_ITEMS = 100


def _exam_from_request():
    raw = request.values.get("exam_id", "")
    if not raw:
        return None
    exam = db_manager.get_session("main").get(Exam, int(raw)) if raw.isdigit() else None
    if not exam:
        abort(404)
    return exam


def _context(form, exam, items, errors=None):
    ctx = _form_context(form, errors)
    if exam:
        ctx["subjects"] = [x for x in ctx["subjects"] if x.class_name == exam.class_name and x.medium == exam.medium]
        sids = {x.id for x in ctx["subjects"]}
        ctx["chapters"] = [c for c in ctx["chapters"] if c.subject_id in sids]
        cids = {c.id for c in ctx["chapters"]}
        ctx["topics"] = [t for t in ctx["topics"] if t.chapter_id in cids]
    return dict(exam=exam, items=items, **ctx)


def read_items(form):
    """Rebuild the reviewed questions from the posted form."""
    try:
        count = max(0, min(int(form.get("count", "0")), MAX_ITEMS))
    except ValueError:
        count = 0
    items = []
    for i in range(count):
        p = f"q{i}_"
        items.append({
            "i": i, "include": form.get(p + "include") == "1",
            "content": (form.get(p + "content") or "").strip(),
            "qtype": form.get(p + "qtype", "short"), "difficulty": form.get(p + "difficulty", "medium"),
            "marks": (form.get(p + "marks") or "").strip(),
            "options": {lab: (form.get(f"{p}opt_{lab}") or "").strip() for lab in LABELS},
            "correct": form.get(p + "correct", ""), "answer": (form.get(p + "answer") or "").strip(),
        })
    return items


@bp.route("/", methods=["GET", "POST"])
@permission_required(PERM)
def upload():
    exam = _exam_from_request()
    cfg = current_app.config
    configured = bool(cfg.get("GEMINI_API_KEY"))
    if exam:
        err = exam_accepts(exam)
        if err:
            flash(err, "error")
            return redirect(url_for("submissions.mine", exam_id=exam.id))
    if request.method == "POST" and configured:
        err = ocr_usage.check_limits(g.user.id, cfg["OCR_USER_DAILY_LIMIT"], cfg["OCR_GLOBAL_DAILY_LIMIT"])
        files = []
        if not err:
            try:
                raw = [(f.filename or "file", f.read()) for f in request.files.getlist("files")]
                files = ocr_service.validate_files(raw, cfg["OCR_MAX_FILES"], cfg["OCR_MAX_FILE_MB"], cfg["OCR_TOTAL_MB"])
                found = ocr_service.extract_questions(files, cfg["GEMINI_API_KEY"], cfg["GEMINI_MODELS"])
            except ocr_service.OcrError as exc:
                err = str(exc)
                if files:                       # the call reached Google but failed
                    ocr_usage.record(g.user.id, len(files), 0, False, err)
            else:
                ocr_usage.record(g.user.id, len(files), len(found), True)
                audit("ocr.extracted", actor=g.user, target_type="exam" if exam else None,
                      target_id=exam.id if exam else None, details={"files": len(files), "questions": len(found)})
                if not found:
                    err = "ছবিতে কোনো প্রশ্ন খুঁজে পাওয়া যায়নি। আরও পরিষ্কার ও কাছ থেকে তোলা ছবি দিন।"
                else:
                    items = [{"i": i, "include": True, "content": q["content"], "qtype": q["qtype"],
                              "difficulty": "medium", "marks": f"{q['marks']:g}" if q["marks"] else "",
                              "options": {lab: q["options"].get(lab, "") for lab in LABELS},
                              "correct": q["correct"], "answer": q["answer"]} for i, q in enumerate(found)]
                    return render_template("ocr/review.html", **_context({}, exam, items))
        flash(err, "error")
    return render_template("ocr/upload.html", exam=exam, configured=configured,
                           max_files=cfg["OCR_MAX_FILES"], max_mb=cfg["OCR_MAX_FILE_MB"])


@bp.get("/bulk")
@permission_required(PERM)
def bulk():
    """Write many questions on one page (no image needed)."""
    exam = _exam_from_request()
    if exam:
        err = exam_accepts(exam)
        if err:
            flash(err, "error")
            return redirect(url_for("submissions.mine", exam_id=exam.id))
    items = [{"i": i, "include": True, "content": "", "qtype": "short", "difficulty": "medium", "marks": "",
              "options": {lab: "" for lab in LABELS}, "correct": "", "answer": ""} for i in range(3)]
    return render_template("ocr/review.html", **_context({}, exam, items), bulk=True)


@bp.post("/save")
@permission_required(PERM)
def save():
    exam = _exam_from_request()
    form = request.form
    items = read_items(form)
    # a card that is ticked but completely empty is just an unused blank card: skip it quietly
    chosen = [it for it in items if it["include"] and (it["content"] or it["answer"] or any(it["options"].values()))]
    errors, prepared = [], []
    s = db_manager.get_session("main")
    if exam:
        err = exam_accepts(exam)
        if err:
            errors.append(err)
    if not chosen:
        errors.append("কমপক্ষে একটি প্রশ্ন বেছে নিন।")
    default_marks = (form.get("default_marks") or "").strip()
    for it in chosen:
        data_in = {"subject_id": form.get("subject_id", ""), "chapter_id": form.get("chapter_id", ""),
                   "topic_id": form.get("topic_id", ""), "qtype": it["qtype"], "difficulty": it["difficulty"],
                   "marks": it["marks"] or default_marks, "content": it["content"], "answer": it["answer"],
                   "explanation": "", "correct": it["correct"]}
        data_in.update({f"opt_{lab}": it["options"][lab] for lab in LABELS})
        data, options, errs = parse_form(s, data_in, allowed_subject_ids(s, g.user))
        subject = data["subject"]
        if exam and subject and (subject.class_name != exam.class_name or subject.medium != exam.medium):
            errs.append("এই পরীক্ষার শ্রেণি ও Medium-এর বিষয় নির্বাচন করুন।")
        errors += [f"প্রশ্ন {it['i'] + 1}: {e}" for e in errs]
        prepared.append((data, options))
    if errors:
        for e in dict.fromkeys(errors):
            flash(e, "error")
        return render_template("ocr/review.html", **_context(form, exam, items)), 400

    created = []
    with db_manager.session_scope("main") as ms:             # all or nothing
        for data, options in prepared:
            q = Question(teacher_id=g.user.id, teacher_name=g.user.full_name, teacher_code=g.user.user_code,
                         class_name="", medium="", qtype="", difficulty="", marks=0, content="")
            apply_data(q, data, options)
            ms.add(q)
            ms.flush()
            add_version(ms, q, g.user, "created")
            if exam:
                ms.add(Submission(exam_id=exam.id, question_id=q.id, teacher_id=g.user.id,
                                  teacher_name=g.user.full_name, teacher_code=g.user.user_code, status="draft"))
            created.append(q.id)
    audit("ocr.saved", actor=g.user, details={"count": len(created), "exam_id": exam.id if exam else None,
                                              "question_ids": created})
    flash(f"{len(created)}টি প্রশ্ন সংরক্ষিত হয়েছে" + (" (খসড়া হিসেবে)।" if exam else "।"), "ok")
    return redirect(url_for("submissions.mine", exam_id=exam.id) if exam else url_for("questions.index", mine=1))
