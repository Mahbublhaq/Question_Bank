from sqlalchemy import Column, DateTime, ForeignKey, Integer, String

from .base import MainBase
from .user import utcnow


class UserPresence(MainBase):
    """When each logged-in person last did something (one row per user)."""
    __tablename__ = "user_presence"
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    last_seen_at = Column(DateTime(timezone=True), default=utcnow, index=True)
    path = Column(String(120), nullable=False, default="")
