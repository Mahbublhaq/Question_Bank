"""Who is using the system right now. Best effort: it must never break a request."""
import logging
import time
from datetime import datetime, timedelta, timezone

from flask import session
from sqlalchemy import delete, select

from app.db import db_manager
from app.models import User, UserPresence

log = logging.getLogger(__name__)
WRITE_EVERY_SECONDS = 10
ACTIVE_NOW_SECONDS = 120
RECENT_SECONDS = 15 * 60


def touch(user, path):
    """Remember that `user` is active. Writes at most once every few seconds per browser."""
    now = time.time()
    if now - session.get("presence_ts", 0) < WRITE_EVERY_SECONDS:
        return
    session["presence_ts"] = now
    try:
        with db_manager.session_scope("main") as s:
            row = s.get(UserPresence, user.id)
            stamp = datetime.now(timezone.utc)
            if row:
                row.last_seen_at, row.path = stamp, path[:120]
            else:
                s.add(UserPresence(user_id=user.id, last_seen_at=stamp, path=path[:120]))
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not record presence: %s", exc.__class__.__name__)
        db_manager.get_session("main").rollback()


def clear(user_id):
    try:
        with db_manager.session_scope("main") as s:
            s.execute(delete(UserPresence).where(UserPresence.user_id == user_id))
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not clear presence: %s", exc.__class__.__name__)
        db_manager.get_session("main").rollback()


def active_users(session_, seconds=ACTIVE_NOW_SECONDS):
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=seconds)
    rows = session_.execute(select(User, UserPresence).join(UserPresence, UserPresence.user_id == User.id)
                            .where(UserPresence.last_seen_at >= cutoff).order_by(UserPresence.last_seen_at.desc())).all()
    out = []
    for user, p in rows:
        seen = p.last_seen_at if p.last_seen_at.tzinfo else p.last_seen_at.replace(tzinfo=timezone.utc)
        out.append({"name": user.full_name, "code": user.user_code, "role": user.role, "path": p.path,
                    "ago": max(0, int((datetime.now(timezone.utc) - seen).total_seconds()))})
    return out
