from sqlalchemy import (Boolean, Column, DateTime, Float, ForeignKey, Integer,
                        String, Text)
from sqlalchemy.orm import relationship

from .base import MainBase
from .user import utcnow

QTYPES = {
    "mcq": "MCQ", "short": "সংক্ষিপ্ত প্রশ্ন", "broad": "রচনামূলক", "creative": "সৃজনশীল",
    "true_false": "সত্য/মিথ্যা", "fill_blank": "শূন্যস্থান পূরণ", "matching": "মিলকরণ",
    "descriptive": "বর্ণনামূলক",
}
DIFFICULTIES = {"easy": "সহজ", "medium": "মাঝারি", "hard": "কঠিন"}


class Question(MainBase):
    __tablename__ = "questions"
    id = Column(Integer, primary_key=True)
    teacher_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    teacher_name = Column(String(120), nullable=False)   # snapshot, survives renames
    teacher_code = Column(String(40), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id"), nullable=False, index=True)
    chapter_id = Column(Integer, ForeignKey("chapters.id"), index=True)
    topic_id = Column(Integer, ForeignKey("topics.id"))
    class_name = Column(String(10), nullable=False, index=True)   # copied from subject for filtering
    medium = Column(String(5), nullable=False)
    qtype = Column(String(20), nullable=False, index=True)
    difficulty = Column(String(10), nullable=False)
    marks = Column(Float, nullable=False)
    content = Column(Text, nullable=False)       # may contain LaTeX between $...$ (Phase 7 renders it)
    answer = Column(Text, nullable=False, default="")
    explanation = Column(Text, nullable=False, default="")
    is_deleted = Column(Boolean, nullable=False, default=False, index=True)  # soft delete
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    subject = relationship("Subject")
    chapter = relationship("Chapter")
    topic = relationship("Topic")
    options = relationship("QuestionOption", cascade="all, delete-orphan",
                           order_by="QuestionOption.label", lazy="selectin")
    versions = relationship("QuestionVersion", order_by="QuestionVersion.version_no",
                            cascade="all, delete-orphan")


class QuestionOption(MainBase):
    __tablename__ = "question_options"
    id = Column(Integer, primary_key=True)
    question_id = Column(Integer, ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True)
    label = Column(String(2), nullable=False)
    text = Column(Text, nullable=False)
    is_correct = Column(Boolean, nullable=False, default=False)


class QuestionVersion(MainBase):
    __tablename__ = "question_versions"
    id = Column(Integer, primary_key=True)
    question_id = Column(Integer, ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True)
    version_no = Column(Integer, nullable=False)
    change_type = Column(String(20), nullable=False)   # created / edited / deleted
    data = Column(Text, nullable=False)                # JSON snapshot
    changed_by_id = Column(Integer, nullable=False)
    changed_by_name = Column(String(120), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
