from urllib.parse import urlparse

from flask import current_app, flash, g, jsonify, redirect, render_template, request, session, url_for
from sqlalchemy import select

from app.auth import bp, login_required
from app.db import db_manager
from app.models import User
from app.models.user import utcnow
from app.services import presence
from app.services.audit import audit, login_event
from app.services.security import (hash_password, login_throttle,
                                   validate_new_password, verify_password)


def _safe_next(target):
    if target and urlparse(target).netloc == "" and target.startswith("/") and not target.startswith("//"):
        return target
    return url_for("main.index")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("main.index"))
    if request.method == "POST":
        code = (request.form.get("user_code") or "").strip()
        password = request.form.get("password") or ""
        key = f"{code.lower()}|{request.remote_addr}"
        if login_throttle.blocked(key):
            flash("অনেকবার ভুল চেষ্টা হয়েছে। ১৫ মিনিট পরে আবার চেষ্টা করুন।", "error")
            return render_template("auth/login.html"), 429
        s = db_manager.get_session("main")
        user = s.execute(select(User).where(User.user_code == code)).scalar_one_or_none()
        ok = bool(user and user.is_active and verify_password(user.password_hash, password))
        if not ok:
            login_throttle.record_failure(key)
            login_event(code, user.id if user else None, False)
            flash("ID বা Password ভুল, অথবা অ্যাকাউন্টটি বন্ধ আছে।", "error")
            return render_template("auth/login.html"), 401
        login_throttle.reset(key)
        session.clear()
        session["uid"] = user.id
        session.permanent = True
        with db_manager.session_scope("main"):
            user.last_login_at = utcnow()
        login_event(code, user.id, True)
        audit("auth.login", actor=user)
        return redirect(_safe_next(request.args.get("next")))
    return render_template("auth/login.html")


@bp.post("/logout")
@login_required
def logout():
    audit("auth.logout", actor=g.user)
    presence.clear(g.user.id)
    session.clear()
    return redirect(url_for("auth.login"))


@bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        old, new, confirm = (request.form.get(k) or "" for k in ("old", "new", "confirm"))
        err = None
        if not verify_password(g.user.password_hash, old):
            err = "বর্তমান Password ভুল।"
        elif new != confirm:
            err = "নতুন Password দুটি মেলেনি।"
        else:
            err = validate_new_password(new)
        if err:
            flash(err, "error")
        else:
            with db_manager.session_scope("main"):
                g.user.password_hash = hash_password(new)
                g.user.must_change_password = False
            audit("auth.password_changed", actor=g.user, target_type="user", target_id=g.user.id)
            flash("Password পরিবর্তন হয়েছে।", "ok")
            return redirect(url_for("main.index"))
    return render_template("auth/change_password.html")


@bp.post("/ping")
@login_required
def ping():
    """Sent by the page while the person is really using it, so they stay logged in."""
    return jsonify(ok=True, timeout=current_app.config.get("IDLE_TIMEOUT_SECONDS", 0))


@bp.get("/idle-logout")
def idle_logout():
    if g.user:
        audit("auth.idle_logout", actor=g.user)
        presence.clear(g.user.id)
    session.clear()
    flash("কিছুক্ষণ কোনো কাজ না করায় নিরাপত্তার জন্য আপনাকে নিজে নিজে logout করা হয়েছে। আবার লগইন করুন।", "error")
    return redirect(url_for("auth.login"))
