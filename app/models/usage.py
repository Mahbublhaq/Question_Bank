from sqlalchemy import Boolean, Column, DateTime, Integer, String

from .base import LogsBase
from .user import utcnow


class AiUsage(LogsBase):
    """One row per OCR/AI call. Lives in the logs database (plain IDs, no foreign keys)."""
    __tablename__ = "ai_usage"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)
    user_id = Column(Integer, index=True)
    kind = Column(String(20), nullable=False)      # ocr
    provider = Column(String(30), nullable=False)
    files = Column(Integer, nullable=False, default=0)
    questions = Column(Integer, nullable=False, default=0)
    ok = Column(Boolean, nullable=False, default=True)
    detail = Column(String(200))
