"""Admin gives each teacher their subjects and each operator their classes."""
from flask import flash, g, redirect, render_template, request, url_for
from sqlalchemy import select

from app.admin import bp
from app.admin.routes import _get_target
from app.auth import permission_required
from app.db import db_manager
from app.models import CLASS_ORDER, Subject
from app.services.assignments import (operator_classes, parse_classes, set_operator_classes,
                                      set_teacher_subjects, teacher_subject_ids)
from app.services.audit import audit


@bp.route("/users/<int:user_id>/assign", methods=["GET", "POST"])
@permission_required("users.manage")
def assign(user_id):
    user = _get_target(user_id)
    s = db_manager.get_session("main")
    if user.role not in ("teacher", "operator"):
        flash("এই Role-এর জন্য বিষয় বা শ্রেণি দেওয়ার দরকার নেই।", "error")
        return redirect(url_for("admin.users"))
    if user.role == "teacher":
        subjects = s.execute(select(Subject)).scalars().all()
        subjects.sort(key=lambda x: (CLASS_ORDER.index(x.class_name), x.medium, x.group_name, x.name))
        if request.method == "POST":
            ids = {int(v) for v in request.form.getlist("subject_ids") if v.isdigit()}
            with db_manager.session_scope("main") as ms:
                n = set_teacher_subjects(ms, user.id, ids)
            audit("assign.subjects", actor=g.user, target_type="user", target_id=user.id, details={"count": n})
            flash(f"{n}টি বিষয় সংরক্ষিত হয়েছে।", "ok")
            return redirect(url_for("admin.assign", user_id=user.id))
        return render_template("admin/assign.html", target=user, subjects=subjects,
                               chosen=teacher_subject_ids(s, user.id), classes_text="")
    current = sorted(operator_classes(s, user.id), key=CLASS_ORDER.index)
    if request.method == "POST":
        classes, err = parse_classes(request.form.get("classes", ""))
        if err:
            flash(err, "error")
        else:
            with db_manager.session_scope("main") as ms:
                n = set_operator_classes(ms, user.id, classes)
            audit("assign.classes", actor=g.user, target_type="user", target_id=user.id, details={"classes": classes})
            flash(f"{n}টি শ্রেণি সংরক্ষিত হয়েছে।", "ok")
            return redirect(url_for("admin.assign", user_id=user.id))
    return render_template("admin/assign.html", target=user, subjects=[], chosen=set(),
                           classes_text=request.form.get("classes") or ", ".join(current))
