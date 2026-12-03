from flask import Blueprint, g, redirect, render_template, url_for

from app.auth import login_required
from app.db import db_manager
from app.models import ROLE_LABELS
from app.services.assignments import operator_classes, teacher_subject_ids
from app.services.permissions import has_permission
from app.services import stats as stats_service
from app.services.setup_check import setup_checklist

bp = Blueprint("main", __name__)


@bp.get("/")
def index():
    if g.user is None:
        return redirect(url_for("auth.login"))
    return redirect(url_for("main.dashboard"))


@bp.get("/dashboard")
@login_required
def dashboard():
    s = db_manager.get_session("main")
    return render_template(
        "dashboard.html", role_label=ROLE_LABELS[g.user.role],
        no_subjects=g.user.role == "teacher" and not teacher_subject_ids(s, g.user.id),
        no_classes=g.user.role == "operator" and not operator_classes(s, g.user.id),
        checklist=setup_checklist(s) if has_permission(g.user.role, "users.manage") else None,
        live=stats_service.collect() if has_permission(g.user.role, "system.view") else None)
