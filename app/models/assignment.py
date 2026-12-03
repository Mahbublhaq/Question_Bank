from sqlalchemy import Column, ForeignKey, Integer, String, UniqueConstraint

from .base import MainBase


class TeacherSubject(MainBase):
    """Which subjects a teacher may add questions for (set by the admin)."""
    __tablename__ = "teacher_subjects"
    __table_args__ = (UniqueConstraint("user_id", "subject_id", name="uq_teacher_subject"),)
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False, index=True)


class OperatorClass(MainBase):
    """Which classes a computer operator finalizes papers for (set by the admin)."""
    __tablename__ = "operator_classes"
    __table_args__ = (UniqueConstraint("user_id", "class_name", name="uq_operator_class"),)
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    class_name = Column(String(10), nullable=False)
