import re

from flask import abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import select

from app.auth import permission_required
from app.db import db_manager
from app.models import AuditLog, LoginHistory, ROLE_LABELS, ROLES, User
from app.admin import bp
from app.services.audit import audit
from app.services.permissions import MANAGEABLE_ROLES, can_manage_role
from app.services.security import (generate_temp_password, hash_password)

CODE_RE = re.compile(r"^[A-Za-z0-9_.-]{3,40}$")


def _get_target(user_id):
    user = db_manager.get_session("main").get(User, user_id)
    if not user:
        abort(404)
    if not can_manage_role(g.user.role, user.role):
        abort(403)
    return user


@bp.get("/users")
@permission_required("users.view")
def users():
    rows = db_manager.get_session("main").execute(select(User).order_by(User.id)).scalars().all()
    return render_template("admin/users.html", users=rows, labels=ROLE_LABELS)


@bp.route("/users/new", methods=["GET", "POST"])
@permission_required("users.manage")
def user_new():
    allowed = [r for r in ROLES if r in MANAGEABLE_ROLES.get(g.user.role, set())]
    if request.method == "POST":
        code = (request.form.get("user_code") or "").strip()
        name = (request.form.get("full_name") or "").strip()
        role = request.form.get("role")
        s = db_manager.get_session("main")
        if not CODE_RE.match(code):
            flash("ID ৩-৪০ অক্ষরের হতে হবে (ইংরেজি অক্ষর, সংখ্যা, _ . -)।", "error")
        elif not name:
            flash("নাম দিন।", "error")
        elif not can_manage_role(g.user.role, role):
            flash("এই Role তৈরির অনুমতি আপনার নেই।", "error")
        elif s.execute(select(User).where(User.user_code == code)).scalar_one_or_none():
            flash("এই ID আগে থেকেই আছে।", "error")
        else:
            temp = generate_temp_password()
            user = User(user_code=code, full_name=name, role=role,
                        password_hash=hash_password(temp), must_change_password=True)
            with db_manager.session_scope("main") as ms:
                ms.add(user)
                ms.flush()
            audit("user.created", actor=g.user, target_type="user", target_id=user.id,
                  details={"user_code": code, "role": role})
            return render_template("admin/temp_password.html", user=user, temp=temp)
    return render_template("admin/user_form.html", roles=allowed, labels=ROLE_LABELS)


@bp.post("/users/<int:user_id>/toggle")
@permission_required("users.manage")
def user_toggle(user_id):
    user = _get_target(user_id)
    if user.id == g.user.id:
        flash("নিজের অ্যাকাউন্ট নিজে বন্ধ করা যাবে না।", "error")
        return redirect(url_for("admin.users"))
    with db_manager.session_scope("main"):
        user.is_active = not user.is_active
    audit("user.enabled" if user.is_active else "user.disabled", actor=g.user,
          target_type="user", target_id=user.id)
    return redirect(url_for("admin.users"))


@bp.post("/users/<int:user_id>/reset-password")
@permission_required("users.manage")
def user_reset_password(user_id):
    user = _get_target(user_id)
    temp = generate_temp_password()
    with db_manager.session_scope("main"):
        user.password_hash = hash_password(temp)
        user.must_change_password = True
    audit("user.password_reset", actor=g.user, target_type="user", target_id=user.id)
    return render_template("admin/temp_password.html", user=user, temp=temp)


@bp.get("/system")
@permission_required("system.view")
def system():
    return render_template("admin/system.html", databases=db_manager.health_all())
