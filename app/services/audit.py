"""Best-effort logging into the logs database.
A log failure must NEVER block the main operation: failed writes are queued
and retried on the next successful write attempt."""
import json
import logging
from collections import deque

from flask import request

from app.db import db_manager
from app.models import AuditLog, LoginHistory

log = logging.getLogger(__name__)
_retry_queue = deque(maxlen=500)


def _client_ip():
    try:
        return request.remote_addr
    except RuntimeError:
        return None


def _write(rows):
    try:
        with db_manager.session_scope("logs") as s:
            for r in rows:
                s.add(r)
        return True
    except Exception as exc:  # noqa: BLE001
        log.error("Log write failed (queued for retry): %s", exc.__class__.__name__)
        return False


def _flush(new_row):
    pending = list(_retry_queue) + [new_row]
    _retry_queue.clear()
    if not _write(pending):
        _retry_queue.extend(pending)


def audit(action, actor=None, target_type=None, target_id=None, details=None):
    row = AuditLog(
        actor_user_id=getattr(actor, "id", None),
        actor_code=getattr(actor, "user_code", None),
        action=action, target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        details=json.dumps(details, ensure_ascii=False) if details else None,
        ip=_client_ip(),
    )
    _flush(row)


def login_event(user_code, user_id, success):
    ua = None
    try:
        ua = (request.headers.get("User-Agent") or "")[:255]
    except RuntimeError:
        pass
    _flush(LoginHistory(user_id=user_id, user_code=user_code, success=success,
                        ip=_client_ip(), user_agent=ua))
