"""The 'Question Paper Set' page: question bank (left) -> A4 page (middle) <- AI assistant (right)."""
import io
from functools import wraps

from flask import (abort, current_app, flash, g, jsonify, redirect, render_template, request,
                   send_file, url_for)
from sqlalchemy import select

from app.auth import login_required
from app.db import db_manager
from app.models import (CLASS_ORDER, EDITABLE_PAPER, MEDIUMS, PAPER_STATUS, QTYPES, SUBMISSION_STATUS, SECTION_ORDER,
                        SECTION_TITLES, Exam, Paper, PaperItem, PaperNote, Question, Subject, Submission)
from app.papers import bp
from app.services import paper_service as ps
from app.services.assignments import can_access_class, operator_classes, teacher_subject_ids
from app.services.audit import audit
from app.services.paper_docx import build_paper_docx, build_source_report
from app.services.permissions import has_permission

TYPE_ORDER = {"selected": 0, "under_review": 1, "submitted": 1}


def _session():
    return db_manager.get_session("main")


def _paper(pid):
    paper = _session().get(Paper, pid)
    if not paper:
        abort(404)
    return paper


def _authorize(paper, edit=True):
    """edit=False is for looking only: an operator may look at a teacher's paper once it was sent."""
    if paper.is_final:
        if not (has_permission(g.user.role, "papers.build") and can_access_class(_session(), g.user, paper.exam.class_name)):
            abort(403)
    elif paper.owner_id == g.user.id:
        return
    elif not edit and paper.status in ("sent", "used", "returned") and has_permission(g.user.role, "submissions.review") \
            and can_access_class(_session(), g.user, paper.exam.class_name):
        return                                       # the operator of that class
    else:
        abort(404)                                   # otherwise a teacher's paper is private


def _can_edit(paper):
    return paper.status in EDITABLE_PAPER and (paper.is_final or paper.owner_id == g.user.id)


def _fail(msg, code=400):
    return jsonify(ok=False, error=msg), code


def mutation(view):
    """Login + access + 'paper is still a draft' for every change to the page."""
    @wraps(view)
    @login_required
    def wrapped(pid, *a, **kw):
        paper = _paper(pid)
        _authorize(paper)
        if paper.status not in EDITABLE_PAPER:
            return _fail("এই প্রশ্নপত্র এখন বদলানো যায় না।", 409)
        return view(paper, *a, **kw)
    return wrapped


def sheet_view(paper):
    total = ps.paper_total(paper.items)
    return dict(paper=paper, school_name=paper.school_name, title=paper.title, class_label=ps.bn(paper.exam.class_name),
                subject=paper.subject.name, duration=paper.duration, instructions=paper.instructions,
                full_marks=ps.bn(paper.full_marks if paper.full_marks else total), total=total,
                sections=ps.build_sections(paper.items))


def bank_for(paper):
    s = _session()
    exam = paper.exam
    qs = s.execute(select(Question).where(
        Question.subject_id == paper.subject_id, Question.class_name == exam.class_name,
        Question.medium == exam.medium, Question.is_deleted.is_(False)).order_by(Question.id.desc()).limit(400)).scalars().all()
    status = dict(s.execute(select(Submission.question_id, Submission.status).where(
        Submission.exam_id == paper.exam_id, Submission.status != "draft")).all())
    used = {i.source_question_id for i in paper.items}
    rows = [{"q": q, "status": status.get(q.id, ""), "used": q.id in used} for q in qs]
    rows.sort(key=lambda r: TYPE_ORDER.get(r["status"], 2))
    return rows


# ------------------------------------------------------------------ choosing a subject
def _choices(exam):
    """(subjects, is_final) the current user may open for this exam."""
    s = _session()
    subjects = s.execute(select(Subject).where(Subject.class_name == exam.class_name, Subject.medium == exam.medium)
                         .order_by(Subject.group_name, Subject.name)).scalars().all()
    if has_permission(g.user.role, "papers.build"):
        if not can_access_class(s, g.user, exam.class_name):
            abort(403)
        return subjects, True
    if has_permission(g.user.role, "papers.draft"):
        mine = teacher_subject_ids(s, g.user.id)
        return [x for x in subjects if x.id in mine], False
    abort(403)


@bp.get("/exam/<int:exam_id>")
@login_required
def choose(exam_id):
    exam = _session().get(Exam, exam_id) or abort(404)
    subjects, final = _choices(exam)
    return render_template("papers/choose.html", exam=exam, subjects=subjects, final=final, mediums=MEDIUMS)


@bp.post("/open")
@login_required
def open_paper():
    s = _session()
    exam = s.get(Exam, int(request.form["exam_id"])) if request.form.get("exam_id", "").isdigit() else None
    subject = s.get(Subject, int(request.form["subject_id"])) if request.form.get("subject_id", "").isdigit() else None
    if not exam or not subject:
        abort(404)
    subjects, final = _choices(exam)
    if subject.id not in {x.id for x in subjects}:
        abort(403)
    with db_manager.session_scope("main") as ms:
        paper, created = ps.get_or_create(ms, exam, subject, g.user, final, current_app.config["SCHOOL_NAME"])
    if created:
        audit("paper.created", actor=g.user, target_type="paper", target_id=paper.id, details={"final": final})
    return redirect(url_for("papers.builder", pid=paper.id))


# ------------------------------------------------------------------ the page
@bp.get("/<int:pid>")
@login_required
def builder(pid):
    paper = _paper(pid)
    _authorize(paper, edit=False)
    s = _session()
    teacher_papers = []
    if paper.is_final:                               # the operator can pick from every teacher's sent paper
        teacher_papers = s.execute(select(Paper).where(
            Paper.exam_id == paper.exam_id, Paper.subject_id == paper.subject_id, Paper.is_final.is_(False),
            Paper.status.in_(("sent", "used"))).order_by(Paper.id)).scalars().all()
    is_owner = not paper.is_final and paper.owner_id == g.user.id
    return render_template("papers/builder.html", paper=paper, v=sheet_view(paper), bank=bank_for(paper) if _can_edit(paper) else [],
                           editable=_can_edit(paper), qtypes=QTYPES, section_order=SECTION_ORDER,
                           section_titles=SECTION_TITLES, statuses=SUBMISSION_STATUS, paper_status=PAPER_STATUS,
                           can_ai=has_permission(g.user.role, "ai.use"), teacher_papers=teacher_papers, is_owner=is_owner,
                           operators=ps.class_operators(s, paper.exam.class_name) if is_owner else [],
                           reviewing=not paper.is_final and not is_owner,
                           can_use=has_permission(g.user.role, "papers.build"))


@bp.get("/<int:pid>/sheet")
@login_required
def sheet(pid):
    paper = _paper(pid)
    _authorize(paper, edit=False)
    return render_template("papers/_sheet.html", v=sheet_view(paper), editable=_can_edit(paper))


def _touch(paper, what, **details):
    audit(f"paper.{what}", actor=g.user, target_type="paper", target_id=paper.id, details=details or None)


@bp.post("/<int:pid>/add")
@mutation
def add(paper):
    qid = (request.get_json(silent=True) or {}).get("question_id")
    q = _session().get(Question, int(qid)) if str(qid).isdigit() else None
    if not q or q.subject_id != paper.subject_id or q.class_name != paper.exam.class_name or q.medium != paper.exam.medium:
        return _fail("প্রশ্নটি এই বিষয়ের নয়।")
    with db_manager.session_scope("main"):
        item, err = ps.add_from_question(paper, q)
    if err:
        return _fail(err)
    _touch(paper, "item_added", question_id=q.id)
    return jsonify(ok=True)


@bp.post("/<int:pid>/add-selected")
@mutation
def add_selected(paper):
    if not paper.is_final:
        return _fail("এটি শুধু চূড়ান্ত প্রশ্নপত্রের জন্য।")
    with db_manager.session_scope("main") as ms:
        n = ps.add_selected(ms, paper)
    _touch(paper, "selected_added", count=n)
    return jsonify(ok=True, added=n)


@bp.post("/<int:pid>/add-custom")
@mutation
def add_custom(paper):
    d = request.get_json(silent=True) or {}
    content, qtype = str(d.get("content") or "").strip(), d.get("qtype")
    marks = ps.clean_marks(d.get("marks", 1))
    if qtype not in SECTION_ORDER or not content or len(content) > 10000 or marks is None:
        return _fail("প্রশ্নের ধরন, লেখা ও নম্বর ঠিকভাবে দিন।")
    import json
    opts = d.get("options") or {}
    options = json.dumps([{"label": k, "text": str(opts[k]).strip()[:2000], "is_correct": False}
                          for k in "ABCD" if str(opts.get(k, "")).strip()], ensure_ascii=False)
    with db_manager.session_scope("main"):
        paper.items.append(PaperItem(paper_id=paper.id, position=max((i.position for i in paper.items), default=0) + 1,
                                     qtype=qtype, content=content, marks=marks, is_custom=True, options=options,
                                     stimulus=str(d.get("stimulus") or "").strip()[:10000],
                                     answer=str(d.get("answer") or "").strip()[:10000]))
    _touch(paper, "custom_added")
    return jsonify(ok=True)


@bp.post("/<int:pid>/item/<int:iid>/update")
@mutation
def update_item(paper, iid):
    item = next((i for i in paper.items if i.id == iid), None)
    if not item:
        return _fail("প্রশ্নটি পাওয়া যায়নি।", 404)
    d = request.get_json(silent=True) or {}
    marks = ps.clean_marks(d.get("marks", item.marks))
    content = str(d.get("content") or "").strip()
    qtype = d.get("qtype", item.qtype)
    opts = d.get("options") or {}
    if marks is None or not content or qtype not in SECTION_ORDER or max(len(content), len(str(d.get("stimulus") or "")),
                                                                        len(str(d.get("answer") or ""))) > 10000:
        return _fail("লেখা ও নম্বর ঠিকভাবে দিন।")
    import json
    with db_manager.session_scope("main"):
        old = {o["label"]: o for o in item.option_list}
        item.options = json.dumps([{"label": k, "text": str(opts[k]).strip()[:2000], "is_correct": old.get(k, {}).get("is_correct", False)}
                                   for k in "ABCD" if str(opts.get(k, "")).strip()], ensure_ascii=False)
        item.content, item.marks, item.qtype = content, marks, qtype
        item.stimulus = str(d.get("stimulus") or "").strip()
        item.answer = str(d.get("answer") or "").strip()
    _touch(paper, "item_edited", item_id=iid)
    return jsonify(ok=True)


@bp.post("/<int:pid>/item/<int:iid>/delete")
@mutation
def delete_item(paper, iid):
    item = next((i for i in paper.items if i.id == iid), None)
    if not item:
        return _fail("প্রশ্নটি পাওয়া যায়নি।", 404)
    with db_manager.session_scope("main"):
        paper.items.remove(item)
    _touch(paper, "item_removed", item_id=iid)
    return jsonify(ok=True)


@bp.post("/<int:pid>/reorder")
@mutation
def reorder(paper):
    order = (request.get_json(silent=True) or {}).get("order")
    if not isinstance(order, list):
        return _fail("ক্রম ঠিক নেই।")
    pos = {int(i): n + 1 for n, i in enumerate(order) if str(i).isdigit()}
    with db_manager.session_scope("main"):
        for item in paper.items:
            if item.id in pos:
                item.position = pos[item.id]
    return jsonify(ok=True)


@bp.post("/<int:pid>/header")
@mutation
def header(paper):
    d = request.get_json(silent=True) or request.form
    marks_raw = str(d.get("full_marks") or "").strip()
    marks = ps.clean_marks(marks_raw) if marks_raw else None
    if marks_raw and marks is None:
        return _fail("পূর্ণমান সংখ্যা হতে হবে।")
    with db_manager.session_scope("main"):
        paper.school_name = str(d.get("school_name") or paper.school_name).strip()[:200]
        paper.title = str(d.get("title") or paper.title).strip()[:200]
        paper.duration = str(d.get("duration") or "").strip()[:60]
        paper.instructions = str(d.get("instructions") or "").strip()[:2000]
        paper.full_marks = marks
    return jsonify(ok=True)


# ------------------------------------------------------------------ downloads
@bp.get("/<int:pid>/draft.docx")
@login_required
def draft_docx(pid):
    paper = _paper(pid)
    _authorize(paper, edit=False)
    data = build_paper_docx(sheet_view(paper), draft=True)
    audit("paper.docx_downloaded", actor=g.user, target_type="paper", target_id=paper.id)
    return send_file(io.BytesIO(data), as_attachment=True, download_name=f"question_paper_{paper.id}_draft.docx",
                     mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@bp.get("/<int:pid>/source.docx")
@login_required
def source_docx(pid):
    paper = _paper(pid)
    _authorize(paper)
    if not paper.is_final:
        abort(404)
    view = sheet_view(paper)
    rows = [{"where": f"{s['title']} {r['label']}", "text": r["item"].content, "teacher": r["item"].source_teacher_name,
             "code": r["item"].source_teacher_code, "marks": ps.bn(r["item"].marks)}
            for s in view["sections"] for r in s["rows"]]
    audit("paper.source_report_downloaded", actor=g.user, target_type="paper", target_id=paper.id)
    return send_file(io.BytesIO(build_source_report(view, rows)), as_attachment=True,
                     download_name=f"question_paper_{paper.id}_sources.docx",
                     mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


# ------------------------------------------------------------------ my papers (the page every teacher/operator starts from)
@bp.get("/")
@login_required
def index():
    s = _session()
    if has_permission(g.user.role, "papers.build"):
        final = True
    elif has_permission(g.user.role, "papers.draft"):
        final = False
    else:
        abort(403)
    mine = teacher_subject_ids(s, g.user.id) if not final else None
    exams = s.execute(select(Exam).order_by(Exam.id.desc())).scalars().all()
    papers = {(p.exam_id, p.subject_id): p for p in s.execute(select(Paper).where(
        Paper.is_final.is_(final), Paper.owner_id.is_(None) if final else Paper.owner_id == g.user.id)
        .order_by(Paper.version)).scalars()}
    groups = []
    for exam in exams:
        if final and not can_access_class(s, g.user, exam.class_name):
            continue
        subjects = s.execute(select(Subject).where(Subject.class_name == exam.class_name, Subject.medium == exam.medium)
                             .order_by(Subject.group_name, Subject.name)).scalars().all()
        if not final:
            subjects = [x for x in subjects if x.id in mine]
        if subjects:
            groups.append((exam, [(x, papers.get((exam.id, x.id))) for x in subjects]))
    why = None
    if not groups:
        if not final and not mine:
            why = "Admin আপনাকে এখনো কোনো বিষয় দেননি। Admin-কে বলুন আপনাকে বিষয় দিতে (ব্যবহারকারী → আপনার নামের পাশে \"বিষয় দিন\")।"
        elif final and not operator_classes(s, g.user.id) and g.user.role == "operator":
            why = "Admin আপনাকে এখনো কোনো শ্রেণি দেননি। Admin-কে বলুন।"
        else:
            why = "আপনার বিষয়/শ্রেণির জন্য এখনো কোনো পরীক্ষা তৈরি হয়নি। Operator বা Admin-কে বলুন \"পরীক্ষা → + নতুন পরীক্ষা\" দিয়ে পরীক্ষা তৈরি করতে।"
    return render_template("papers/index.html", groups=groups, final=final, why=why, mediums=MEDIUMS,
                           paper_status=PAPER_STATUS)


# ------------------------------------------------------------------ send to the computer operator
@bp.post("/<int:pid>/send")
@login_required
def send(pid):
    paper = _paper(pid)
    _authorize(paper)
    with db_manager.session_scope("main") as ms:
        err = ps.send_to_operator(ms, paper, g.user)
    if err:
        flash(err, "error")
    else:
        audit("paper.sent", actor=g.user, target_type="paper", target_id=paper.id,
              details={"class": paper.exam.class_name, "items": len(paper.items)})
        flash("প্রশ্নপত্র কম্পিউটার অপারেটরের কাছে পাঠানো হয়েছে। অপারেটর ফেরত না দেওয়া পর্যন্ত এটি বদলানো যাবে না।", "ok")
    return redirect(url_for("papers.builder", pid=paper.id))


@bp.post("/<int:pid>/return")
@login_required
def return_paper(pid):
    paper = _paper(pid)
    _authorize(paper, edit=False)
    if paper.is_final or paper.owner_id == g.user.id or not has_permission(g.user.role, "submissions.review"):
        abort(403)
    comment = (request.form.get("comment") or "").strip()[:1000]
    if paper.status != "sent":
        flash("এই প্রশ্নপত্র এখন ফেরত পাঠানো যাবে না।", "error")
    elif not comment:
        flash("ফেরত পাঠানোর কারণ লিখুন, যাতে শিক্ষক বুঝতে পারেন কী ঠিক করতে হবে।", "error")
    else:
        with db_manager.session_scope("main") as ms:
            ps.return_to_teacher(ms, paper, g.user, comment)
        audit("paper.returned", actor=g.user, target_type="paper", target_id=paper.id)
        flash("শিক্ষকের কাছে ফেরত পাঠানো হয়েছে।", "ok")
    return redirect(url_for("papers.builder", pid=paper.id))


@bp.post("/<int:pid>/use")
@login_required
def use_paper(pid):
    """Operator takes every question of a teacher's paper into the final paper."""
    paper = _paper(pid)
    _authorize(paper, edit=False)
    s = _session()
    if paper.is_final or paper.owner_id == g.user.id or not has_permission(g.user.role, "papers.build"):
        abort(403)
    with db_manager.session_scope("main") as ms:
        final, _ = ps.get_or_create(ms, paper.exam, paper.subject, g.user, True, current_app.config["SCHOOL_NAME"])
        n = ps.import_paper(ms, final, paper, g.user)
    audit("paper.imported", actor=g.user, target_type="paper", target_id=final.id, details={"from": paper.id, "added": n})
    flash(f"{n}টি প্রশ্ন চূড়ান্ত প্রশ্নপত্রে নেওয়া হয়েছে। এবার সম্পাদনা করুন।", "ok")
    return redirect(url_for("papers.builder", pid=final.id))


@bp.post("/<int:pid>/add-item")
@mutation
def add_item(paper):
    """Final paper: copy one question from a teacher's sent paper."""
    if not paper.is_final:
        return _fail("এটি শুধু চূড়ান্ত প্রশ্নপত্রের জন্য।")
    iid = (request.get_json(silent=True) or {}).get("item_id")
    src = _session().get(PaperItem, int(iid)) if str(iid).isdigit() else None
    teacher_paper = _session().get(Paper, src.paper_id) if src else None
    if not src or not teacher_paper or teacher_paper.is_final or teacher_paper.exam_id != paper.exam_id \
            or teacher_paper.subject_id != paper.subject_id or teacher_paper.status not in ("sent", "used"):
        return _fail("প্রশ্নটি পাওয়া যায়নি।")
    with db_manager.session_scope("main"):
        item = ps.copy_item(paper, src)
    if not item:
        return _fail("প্রশ্নটি আগেই পেজে আছে।")
    _touch(paper, "item_added", from_paper=teacher_paper.id)
    return jsonify(ok=True)
