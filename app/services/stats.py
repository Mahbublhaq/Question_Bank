"""Live numbers for the admin dashboard. Only things we can really measure are returned;
anything else is None (the page then shows a dash instead of an invented value)."""
import os
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text

from app.db import db_manager
from app.models import (AuditLog, Exam, LoginHistory, Paper, Question, Submission, User)
from app.services import presence
from app.services.timeutil import DHAKA

DB_LABELS = {"main": "মূল ডাটাবেস (প্রশ্ন, ব্যবহারকারী, প্রশ্নপত্র)", "logs": "লগ ডাটাবেস (Audit Log, Login History)"}
BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
DAYS = ["সোম", "মঙ্গল", "বুধ", "বৃহঃ", "শুক্র", "শনি", "রবি"]


NO_SERVER = {"available": False, "cpu": None, "cores": None, "ram": None, "ram_used_mb": None, "ram_total_mb": None,
             "disk": None, "app_mb": None, "uptime_min": None}


def server_stats():
    """CPU / memory of the computer that runs this application (needs the psutil package)."""
    try:
        import psutil
    except ImportError:
        return dict(NO_SERVER)
    vm = psutil.virtual_memory()
    proc = psutil.Process()
    try:
        disk = psutil.disk_usage(os.path.abspath(os.sep)).percent
    except OSError:
        disk = None
    return {"available": True, "cpu": psutil.cpu_percent(interval=0.2), "cores": psutil.cpu_count(),
            "ram": vm.percent, "ram_used_mb": round(vm.used / 1048576), "ram_total_mb": round(vm.total / 1048576),
            "disk": disk, "app_mb": round(proc.memory_info().rss / 1048576, 1),
            "uptime_min": int((time.time() - proc.create_time()) / 60)}


def database_stats():
    out = []
    for name, h in db_manager.health_all().items():
        used, limit = h["used_mb"], h["limit_mb"]
        item = {"key": name, "label": DB_LABELS.get(name, name), "status": h["status"], "latency_ms": h["latency_ms"],
                "used_mb": used, "limit_mb": limit, "error": h["error"], "connections": None,
                "free_mb": None, "percent": None}
        if used is not None and limit:
            item["free_mb"] = round(max(limit - used, 0), 2)
            item["percent"] = round(min(used / limit * 100, 100), 1)
        engine = db_manager.engines[name]
        if engine.dialect.name == "postgresql" and h["status"] == "up":
            try:
                with engine.connect() as conn:
                    item["connections"] = conn.execute(
                        text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")).scalar()
            except Exception:  # noqa: BLE001
                pass
        out.append(item)
    return out


def counts(s):
    def n(stmt):
        return s.execute(stmt).scalar() or 0
    return {"users": n(select(func.count()).select_from(User).where(User.is_active.is_(True))),
            "teachers": n(select(func.count()).select_from(User).where(User.role == "teacher", User.is_active.is_(True))),
            "questions": n(select(func.count()).select_from(Question).where(Question.is_deleted.is_(False))),
            "exams": n(select(func.count()).select_from(Exam)),
            "papers_sent": n(select(func.count()).select_from(Paper).where(Paper.is_final.is_(False), Paper.status == "sent")),
            "to_review": n(select(func.count()).select_from(Submission).where(Submission.status.in_(("submitted", "under_review"))))}


def activity_week(logs_session):
    """Actions and successful logins per day for the last 7 days (Bangladesh days)."""
    today = datetime.now(DHAKA).replace(hour=0, minute=0, second=0, microsecond=0)
    days = []
    try:
        for back in range(6, -1, -1):
            start = today - timedelta(days=back)
            a, b = start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(timezone.utc)
            acts = logs_session.execute(select(func.count()).select_from(AuditLog).where(
                AuditLog.created_at >= a, AuditLog.created_at < b)).scalar() or 0
            logins = logs_session.execute(select(func.count()).select_from(LoginHistory).where(
                LoginHistory.success.is_(True), LoginHistory.created_at >= a, LoginHistory.created_at < b)).scalar() or 0
            days.append({"label": DAYS[start.weekday()], "date": str(start.day).translate(BN), "actions": acts, "logins": logins})
    except Exception:  # noqa: BLE001
        logs_session.rollback()
        return []
    top = max([d["actions"] for d in days] + [d["logins"] for d in days] + [1])
    for d in days:
        d["a_pct"], d["l_pct"] = round(d["actions"] / top * 100), round(d["logins"] / top * 100)
    return days


def collect():
    main, logs = db_manager.get_session("main"), db_manager.get_session("logs")
    now_list = presence.active_users(main, presence.ACTIVE_NOW_SECONDS)
    return {"server": {**NO_SERVER, **server_stats()}, "databases": database_stats(), "counts": counts(main),
            "active_now": now_list, "active_recent": len(presence.active_users(main, presence.RECENT_SECONDS)),
            "week": activity_week(logs), "time": datetime.now(DHAKA).strftime("%H:%M:%S")}
