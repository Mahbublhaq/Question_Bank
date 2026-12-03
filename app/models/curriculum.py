from sqlalchemy import Column, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship

from .base import MainBase

CLASS_ORDER = ["KG"] + [str(i) for i in range(1, 13)]
MEDIUMS = {"bn": "বাংলা", "en": "English"}


class Subject(MainBase):
    __tablename__ = "subjects"
    __table_args__ = (UniqueConstraint("class_name", "medium", "group_name", "name", "version",
                                       name="uq_subject"),)
    id = Column(Integer, primary_key=True)
    class_name = Column(String(10), nullable=False, index=True)   # KG, 1..12
    medium = Column(String(5), nullable=False)                    # bn / en
    group_name = Column(String(40), nullable=False, default="")   # Science / Humanities / ...
    name = Column(String(150), nullable=False)
    version = Column(String(20), nullable=False, default="")      # curriculum version, e.g. 2024
    chapters = relationship("Chapter", back_populates="subject", cascade="all, delete-orphan",
                            order_by="Chapter.number, Chapter.id")

    @property
    def label(self):
        parts = [f"Class {self.class_name}", MEDIUMS.get(self.medium, self.medium)]
        if self.group_name:
            parts.append(self.group_name)
        parts.append(self.name)
        return " · ".join(parts)


class Chapter(MainBase):
    __tablename__ = "chapters"
    __table_args__ = (UniqueConstraint("subject_id", "name", name="uq_chapter"),)
    id = Column(Integer, primary_key=True)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False, index=True)
    number = Column(Integer, nullable=False, default=0)
    name = Column(String(250), nullable=False)
    subject = relationship("Subject", back_populates="chapters")
    topics = relationship("Topic", back_populates="chapter", cascade="all, delete-orphan",
                          order_by="Topic.id")


class Topic(MainBase):
    __tablename__ = "topics"
    __table_args__ = (UniqueConstraint("chapter_id", "name", name="uq_topic"),)
    id = Column(Integer, primary_key=True)
    chapter_id = Column(Integer, ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(250), nullable=False)
    chapter = relationship("Chapter", back_populates="topics")
