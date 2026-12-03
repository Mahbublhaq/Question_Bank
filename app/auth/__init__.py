import time
from functools import wraps

from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, request, session, url_for

from app.db import db_manager
from app.models import User
from app.services import presence
from app.services.permissions import has_permission

bp = Blueprint("auth", __name__, url_prefix="/auth")


def load_current_user():
    """Runs on every request: re-checks the user, and logs out people who were idle too long."""
    g.user = None
    uid = session.get("uid")
    if not uid:
        return
    now = time.time()
    timeout = current_app.config.get("IDLE_TIMEOUT_SECONDS", 0)
    last = session.get("last_seen")
    if timeout and last and now - last > timeout:
        presence.clear(uid)
        session.clear()
        flash("কিছুক্ষণ কোনো কাজ না করায় নিরাপত্তার জন্য আপনাকে নিজে নিজে logout করা হয়েছে। আবার লগইন করুন।", "error")
        return
    user = db_manager.get_session("main").get(User, uid)
    if not (user and user.is_active):
        session.clear()  # disabled or deleted account: kick out
        return
    g.user = user
    # background polling (live dashboard) and static files must not keep a session alive
    if request.endpoint != "static" and request.headers.get("X-Background") != "1":
        session["last_seen"] = now
        presence.touch(user, request.path)


def _wants_json():
    return bool(request.headers.get("X-CSRF-Token")) or request.is_json


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if g.user is None:
            if _wants_json():                      # a background request from our own JavaScript
                return jsonify(ok=False, login=True, error="সেশন শেষ হয়েছে। আবার লগইন করুন।"), 401
            return redirect(url_for("auth.login", next=request.path))
        if g.user.must_change_password and request.endpoint not in ("auth.change_password", "auth.logout"):
            return redirect(url_for("auth.change_password"))
        return view(*a, **kw)
    return wrapped


def permission_required(perm):
    def deco(view):
        @wraps(view)
        @login_required
        def wrapped(*a, **kw):
            if not has_permission(g.user.role, perm):
                abort(403)
            return view(*a, **kw)
        return wrapped
    return deco


from . import routes  # noqa: E402,F401
