from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Integer, String

from .base import MainBase

ROLES = ("super_admin", "admin", "operator", "head_teacher", "teacher")
ROLE_LABELS = {
    "super_admin": "Super Admin",
    "admin": "Admin",
    "operator": "Computer Operator",
    "head_teacher": "Head Teacher",
    "teacher": "Teacher",
}


def utcnow():
    return datetime.now(timezone.utc)


class User(MainBase):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    user_code = Column(String(40), unique=True, nullable=False, index=True)  # login ID
    full_name = Column(String(120), nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default="teacher")
    is_active = Column(Boolean, nullable=False, default=True)
    must_change_password = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    last_login_at = Column(DateTime(timezone=True))
