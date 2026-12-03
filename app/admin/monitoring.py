"""Live statistics for the dashboard, and the Audit Log page with its delete tools."""
from datetime import datetime, timedelta, timezone

from flask import flash, g, jsonify, redirect, render_template, request, url_for
from sqlalchemy import delete, func, or_, select

from app.admin import bp
from app.auth import permission_required
from app.db import db_manager
from app.models import AuditLog, LoginHistory
from app.services import stats
from app.services.audit import audit

PER_PAGE = 50
KINDS = {"audit": AuditLog, "logins": LoginHistory}


@bp.get("/stats.json")
@permission_required("system.view")
def stats_json():
    return jsonify(stats.collect())


@bp.get("/audit")
@permission_required("audit.view")
def audit_view():
    kind = "logins" if request.args.get("kind") == "logins" else "audit"
    model, q = KINDS[kind], (request.args.get("q") or "").strip()
    s = db_manager.get_session("logs")
    stmt = select(model)
    if q and kind == "audit":
        stmt = stmt.where(or_(AuditLog.action.contains(q, autoescape=True), AuditLog.actor_code.contains(q, autoescape=True),
                              AuditLog.target_type.contains(q, autoescape=True)))
    elif q:
        stmt = stmt.where(or_(LoginHistory.user_code.contains(q, autoescape=True), LoginHistory.ip.contains(q, autoescape=True)))
    total = s.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
    raw = request.args.get("page", "1")
    pages = max((total + PER_PAGE - 1) // PER_PAGE, 1)
    page = min(max(int(raw) if raw.isdigit() else 1, 1), pages)
    rows = s.execute(stmt.order_by(model.id.desc()).limit(PER_PAGE).offset((page - 1) * PER_PAGE)).scalars().all()
    totals = {k: s.execute(select(func.count()).select_from(m)).scalar() or 0 for k, m in KINDS.items()}
    return render_template("admin/audit.html", kind=kind, q=q, rows=rows, total=total, page=page, pages=pages, totals=totals)


@bp.post("/audit/clear")
@permission_required("audit.delete")
def audit_clear():
    """Only the Super Admin. The deletion itself is written to the (new) Audit Log afterwards."""
    f = request.form
    kind = "logins" if f.get("kind") == "logins" else "audit"
    model, mode = KINDS[kind], f.get("mode")
    back = redirect(url_for("admin.audit_view", kind=kind))
    cond, detail = None, {"kind": kind, "mode": mode}
    if mode == "older":
        days = int(f["days"]) if (f.get("days") or "").isdigit() else 0
        if not 1 <= days <= 3650:
            flash("কত দিনের পুরোনো লগ মুছবেন তা ১ থেকে ৩৬৫০-এর মধ্যে লিখুন।", "error")
            return back
        cond, detail["days"] = model.created_at < datetime.now(timezone.utc) - timedelta(days=days), days
    elif mode == "selected":
        ids = [int(i) for i in f.getlist("ids") if i.isdigit()][:500]
        if not ids:
            flash("মোছার জন্য কোনো সারি বাছা হয়নি।", "error")
            return back
        cond = model.id.in_(ids)
    elif mode == "all":
        if (f.get("confirm") or "").strip() != "DELETE":
            flash("সব মুছতে চাইলে নিশ্চিত করার ঘরে বড় হাতের অক্ষরে DELETE লিখুন।", "error")
            return back
    else:
        flash("কী মুছবেন তা বেছে নিন।", "error")
        return back
    stmt = delete(model) if cond is None else delete(model).where(cond)
    with db_manager.session_scope("logs") as s:
        n = s.execute(stmt).rowcount or 0
    detail["deleted"] = n
    audit("audit.cleared", actor=g.user, details=detail)
    flash(f"{n}টি সারি মুছে ফেলা হয়েছে।", "ok")
    return back
