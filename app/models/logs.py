from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text

from .base import LogsBase
from .user import utcnow


class AuditLog(LogsBase):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)
    actor_user_id = Column(Integer, index=True)       # plain ID, no foreign key
    actor_code = Column(String(40))
    action = Column(String(60), nullable=False, index=True)
    target_type = Column(String(40))
    target_id = Column(String(40))
    details = Column(Text)
    ip = Column(String(64))


class LoginHistory(LogsBase):
    __tablename__ = "login_history"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)
    user_id = Column(Integer, index=True)
    user_code = Column(String(40), index=True)
    success = Column(Boolean, nullable=False)
    ip = Column(String(64))
    user_agent = Column(String(255))
