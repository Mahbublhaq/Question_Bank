"""Daily limits for OCR and the AI assistant, counted in the logs database (best effort)."""
import logging
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.db import db_manager
from app.models import AiUsage
from app.services.timeutil import DHAKA

log = logging.getLogger(__name__)


def _day_start_utc():
    now = datetime.now(DHAKA)
    return now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


def used_today(user_id=None, kind="ocr"):
    """Successful calls today (Bangladesh time). 0 if the logs database is unreachable."""
    try:
        stmt = select(func.count()).select_from(AiUsage).where(
            AiUsage.kind == kind, AiUsage.ok.is_(True), AiUsage.created_at >= _day_start_utc())
        if user_id is not None:
            stmt = stmt.where(AiUsage.user_id == user_id)
        return db_manager.get_session("logs").execute(stmt).scalar() or 0
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not read usage: %s", exc.__class__.__name__)
        db_manager.get_session("logs").rollback()
        return 0


def record(user_id, files, questions, ok, detail="", kind="ocr"):
    try:
        with db_manager.session_scope("logs") as s:
            s.add(AiUsage(user_id=user_id, kind=kind, provider="gemini", files=files,
                          questions=questions, ok=ok, detail=detail[:200]))
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not record usage: %s", exc.__class__.__name__)


def check_limits(user_id, user_limit, global_limit, kind="ocr"):
    """Returns an error message or None."""
    what = "ছবি থেকে প্রশ্ন বের করেছেন" if kind == "ocr" else "AI সহকারী ব্যবহার করেছেন"
    if used_today(user_id, kind) >= user_limit:
        return f"আজ আপনি সর্বোচ্চ {user_limit}বার {what}। কাল আবার চেষ্টা করুন।"
    if used_today(None, kind) >= global_limit:
        return "আজ পুরো স্কুলের জন্য এই সুবিধার সীমা শেষ। কাল আবার চেষ্টা করুন।"
    return None
