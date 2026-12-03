from datetime import datetime, timezone

from flask import abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import func, select

from app.auth import login_required, permission_required
from app.db import db_manager
from app.exams import bp
from app.models import (CLASS_ORDER, MEDIUMS, SUBMISSION_STATUS, Exam, Subject, Submission,
                        TeacherSubject)
from app.services.assignments import can_access_class, operator_classes
from app.services.audit import audit
from app.services.submission_service import exam_accepts
from app.services.timeutil import parse_dhaka_local


def _visible(s, exams):
    """Teachers see exams for their own subjects, operators for their own classes."""
    if g.user.role == "teacher":
        pairs = set(s.execute(select(Subject.class_name, Subject.medium).join(
            TeacherSubject, TeacherSubject.subject_id == Subject.id).where(TeacherSubject.user_id == g.user.id)).all())
        return [e for e in exams if (e.class_name, e.medium) in pairs]
    if g.user.role == "operator":
        classes = operator_classes(s, g.user.id)
        return [e for e in exams if e.class_name in classes]
    return exams


@bp.get("/")
@login_required
def index():
    s = db_manager.get_session("main")
    exams = _visible(s, s.execute(select(Exam).order_by(Exam.id.desc())).scalars().all())
    stmt = select(Submission.exam_id, Submission.status, func.count()).group_by(Submission.exam_id, Submission.status)
    if g.user.role == "teacher":
        stmt = stmt.where(Submission.teacher_id == g.user.id)   # teachers only see their own counts
    counts = {}
    for exam_id, status, n in s.execute(stmt):
        counts.setdefault(exam_id, {})[status] = n
    rows = [(e, exam_accepts(e), counts.get(e.id, {})) for e in exams]
    return render_template("exams/list.html", rows=rows, mediums=MEDIUMS, statuses=SUBMISSION_STATUS)


@bp.route("/new", methods=["GET", "POST"])
@permission_required("exams.manage")
def new():
    f = request.form
    s = db_manager.get_session("main")
    classes = CLASS_ORDER
    if g.user.role == "operator":
        mine = operator_classes(s, g.user.id)
        classes = [c for c in CLASS_ORDER if c in mine]
        if not classes:
            flash("আপনাকে এখনো কোনো শ্রেণি দেওয়া হয়নি। Admin-কে বলুন।", "error")
    if request.method == "POST":
        name = (f.get("name") or "").strip()
        errors = []
        if not name or len(name) > 150:
            errors.append("পরীক্ষার নাম দিন (সর্বোচ্চ ১৫০ অক্ষর)।")
        if f.get("class_name") not in classes:
            errors.append("শ্রেণি নির্বাচন করুন (আপনার দায়িত্বের শ্রেণি থেকে)।")
        if f.get("medium") not in MEDIUMS:
            errors.append("Medium নির্বাচন করুন।")
        try:
            deadline = parse_dhaka_local(f.get("deadline"))
        except ValueError:
            deadline = None
            errors.append("সময়সীমার তারিখ ঠিক নয়।")
        if deadline and deadline < datetime.now(timezone.utc):
            errors.append("সময়সীমা অতীতের হতে পারে না।")
        if not errors:
            exam = Exam(name=name, class_name=f["class_name"], medium=f["medium"], deadline=deadline,
                        instructions=(f.get("instructions") or "").strip()[:2000],
                        created_by_id=g.user.id, created_by_name=g.user.full_name)
            with db_manager.session_scope("main") as ms:
                ms.add(exam)
                ms.flush()
            audit("exam.created", actor=g.user, target_type="exam", target_id=exam.id, details={"name": name})
            flash("পরীক্ষা তৈরি হয়েছে। শিক্ষকরা এখন প্রশ্ন জমা দিতে পারবেন।", "ok")
            return redirect(url_for("exams.index"))
        for e in errors:
            flash(e, "error")
    return render_template("exams/form.html", f=f, classes=classes, mediums=MEDIUMS)


@bp.post("/<int:exam_id>/toggle")
@permission_required("exams.manage")
def toggle(exam_id):
    s = db_manager.get_session("main")
    exam = s.get(Exam, exam_id)
    if not exam:
        abort(404)
    if not can_access_class(s, g.user, exam.class_name):
        abort(403)
    with db_manager.session_scope("main"):
        exam.is_open = not exam.is_open
    audit("exam.opened" if exam.is_open else "exam.closed", actor=g.user, target_type="exam", target_id=exam.id)
    return redirect(url_for("exams.index"))
