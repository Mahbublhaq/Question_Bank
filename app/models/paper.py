import json

from sqlalchemy import (Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text)
from sqlalchemy.orm import relationship

from .base import MainBase
from .user import utcnow

# order of the sections on the A4 page (follows the school's sketch)
SECTION_ORDER = ["mcq", "short", "creative", "broad", "matching", "true_false", "fill_blank", "descriptive"]
SECTION_TITLES = {"mcq": "বহুনির্বাচনি প্রশ্ন", "short": "সংক্ষিপ্ত প্রশ্ন", "creative": "সৃজনশীল প্রশ্ন",
                  "broad": "রচনামূলক প্রশ্ন", "matching": "বাম-ডান (মিলকরণ)", "true_false": "সত্য/মিথ্যা",
                  "fill_blank": "শূন্যস্থান পূরণ", "descriptive": "বর্ণনামূলক প্রশ্ন"}


PAPER_STATUS = {"draft": "খসড়া", "sent": "অপারেটরের কাছে পাঠানো হয়েছে", "returned": "ফেরত এসেছে (সংশোধন করুন)",
                "used": "চূড়ান্ত প্রশ্নপত্রে নেওয়া হয়েছে"}
EDITABLE_PAPER = ("draft", "returned")          # the owner may still change the paper


class Paper(MainBase):
    """A question paper. is_final=False: a teacher's own draft set. is_final=True: the operator's paper."""
    __tablename__ = "papers"
    id = Column(Integer, primary_key=True)
    exam_id = Column(Integer, ForeignKey("exams.id"), nullable=False, index=True)
    subject_id = Column(Integer, ForeignKey("subjects.id"), nullable=False, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), index=True)      # set for a teacher's draft only
    is_final = Column(Boolean, nullable=False, default=False)
    school_name = Column(String(200), nullable=False, default="")
    title = Column(String(200), nullable=False, default="")
    duration = Column(String(60), nullable=False, default="")
    full_marks = Column(Float)                                           # empty = sum of all questions
    instructions = Column(Text, nullable=False, default="")
    status = Column(String(20), nullable=False, default="draft")
    version = Column(Integer, nullable=False, default=1)
    created_by_id = Column(Integer, nullable=False)
    created_by_name = Column(String(120), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    exam = relationship("Exam")
    subject = relationship("Subject")
    items = relationship("PaperItem", order_by="PaperItem.position, PaperItem.id", cascade="all, delete-orphan")
    notes = relationship("PaperNote", order_by="PaperNote.id", cascade="all, delete-orphan")


class PaperItem(MainBase):
    """An independent, editable copy of a question. The bank question is never changed."""
    __tablename__ = "paper_items"
    id = Column(Integer, primary_key=True)
    paper_id = Column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False, index=True)
    position = Column(Integer, nullable=False, default=0)
    qtype = Column(String(20), nullable=False)
    source_question_id = Column(Integer, ForeignKey("questions.id"), index=True)   # traceable original
    source_submission_id = Column(Integer)
    source_teacher_id = Column(Integer)
    source_teacher_name = Column(String(120), nullable=False, default="")
    source_teacher_code = Column(String(40), nullable=False, default="")
    content = Column(Text, nullable=False, default="")
    stimulus = Column(Text, nullable=False, default="")                  # creative: the stimulus box
    options = Column(Text, nullable=False, default="[]")                 # JSON [{"label","text","is_correct"}]
    answer = Column(Text, nullable=False, default="")
    marks = Column(Float, nullable=False, default=0)
    is_custom = Column(Boolean, nullable=False, default=False)           # typed by hand or made with AI

    @property
    def option_list(self):
        try:
            return json.loads(self.options or "[]")
        except ValueError:
            return []


class PaperNote(MainBase):
    """History of a paper: when it was sent, returned (with the operator's comment) or used."""
    __tablename__ = "paper_notes"
    id = Column(Integer, primary_key=True)
    paper_id = Column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False, index=True)
    author_id = Column(Integer, nullable=False)
    author_name = Column(String(120), nullable=False)
    kind = Column(String(20), nullable=False)            # sent / return / used
    body = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)
