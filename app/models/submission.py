from sqlalchemy import (Boolean, Column, DateTime, ForeignKey, Integer, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import relationship

from .base import MainBase
from .user import utcnow

SUBMISSION_STATUS = {
    "draft": "খসড়া",
    "submitted": "জমা দেওয়া হয়েছে",
    "under_review": "যাচাই চলছে",
    "selected": "নির্বাচিত",
    "rejected": "নির্বাচিত হয়নি",
    "returned": "সংশোধনের জন্য ফেরত",
}
EDITABLE_STATUSES = ("draft", "returned")                 # teacher may edit / (re)submit
LOCKED_STATUSES = ("submitted", "under_review", "selected")   # question must not change


class Exam(MainBase):
    __tablename__ = "exams"
    id = Column(Integer, primary_key=True)
    name = Column(String(150), nullable=False)
    class_name = Column(String(10), nullable=False, index=True)
    medium = Column(String(5), nullable=False)
    deadline = Column(DateTime(timezone=True))             # stored in UTC
    is_open = Column(Boolean, nullable=False, default=True)
    instructions = Column(Text, nullable=False, default="")
    created_by_id = Column(Integer, nullable=False)
    created_by_name = Column(String(120), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Submission(MainBase):
    __tablename__ = "submissions"
    __table_args__ = (UniqueConstraint("exam_id", "question_id", name="uq_submission"),)
    id = Column(Integer, primary_key=True)
    exam_id = Column(Integer, ForeignKey("exams.id"), nullable=False, index=True)
    question_id = Column(Integer, ForeignKey("questions.id"), nullable=False, index=True)
    teacher_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    teacher_name = Column(String(120), nullable=False)
    teacher_code = Column(String(40), nullable=False)
    status = Column(String(20), nullable=False, default="draft", index=True)
    snapshot = Column(Text)                                # frozen copy taken at submit time
    submitted_at = Column(DateTime(timezone=True))
    revision_requested = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    exam = relationship("Exam")
    question = relationship("Question", backref="submissions")
    comments = relationship("SubmissionComment", order_by="SubmissionComment.id",
                            cascade="all, delete-orphan")


class SubmissionComment(MainBase):
    __tablename__ = "submission_comments"
    id = Column(Integer, primary_key=True)
    submission_id = Column(Integer, ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False, index=True)
    author_id = Column(Integer, nullable=False)
    author_name = Column(String(120), nullable=False)
    kind = Column(String(20), nullable=False)              # revision_request / review
    body = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
