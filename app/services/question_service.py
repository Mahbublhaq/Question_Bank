"""Business rules for the Question Bank (kept out of the routes)."""
import json

from sqlalchemy import func, select

from app.models import (DIFFICULTIES, LOCKED_STATUSES, QTYPES, Chapter, Question, QuestionOption,
                        QuestionVersion, Subject, Topic)
from app.services.permissions import has_permission

LABELS = ["A", "B", "C", "D"]
MAX_TEXT = 10000


def can_edit(user, question):
    """Owner, or a moderator (admin override). A question that was submitted for an
    exam is locked: only a moderator can still change it (and it is audited)."""
    moderator = has_permission(user.role, "questions.moderate")
    if moderator:
        return True
    if question.teacher_id != user.id:
        return False
    return not any(s.status in LOCKED_STATUSES for s in question.submissions)


def parse_form(session, form, allowed_subject_ids=None):
    """Validate a submitted form. Returns (data, options, errors)."""
    errors = []

    def to_int(name):
        v = (form.get(name) or "").strip()
        return int(v) if v.isdigit() else None

    subject = session.get(Subject, to_int("subject_id")) if to_int("subject_id") else None
    if not subject:
        errors.append("বিষয় নির্বাচন করুন।")
    elif allowed_subject_ids is not None and subject.id not in allowed_subject_ids:
        errors.append("এই বিষয়ে প্রশ্ন যোগ করার অনুমতি আপনার নেই (Admin আপনাকে এই বিষয় দেননি)।")
    chapter = session.get(Chapter, to_int("chapter_id")) if to_int("chapter_id") else None
    if chapter and (not subject or chapter.subject_id != subject.id):
        errors.append("অধ্যায়টি এই বিষয়ের নয়।")
        chapter = None
    topic = session.get(Topic, to_int("topic_id")) if to_int("topic_id") else None
    if topic and (not chapter or topic.chapter_id != chapter.id):
        errors.append("Topic-টি এই অধ্যায়ের নয়।")
        topic = None

    qtype, diff = form.get("qtype"), form.get("difficulty")
    if qtype not in QTYPES:
        errors.append("প্রশ্নের ধরন ভুল।")
    if diff not in DIFFICULTIES:
        errors.append("কাঠিন্য ভুল।")
    try:
        marks = float(form.get("marks") or "")
        if not 0 < marks <= 1000:
            raise ValueError
    except ValueError:
        errors.append("নম্বর ০-এর বেশি ও ১০০০-এর কম একটি সংখ্যা হতে হবে।")
        marks = 0

    content = (form.get("content") or "").strip()
    answer = (form.get("answer") or "").strip()
    explanation = (form.get("explanation") or "").strip()
    if not content:
        errors.append("প্রশ্ন লিখুন।")
    if max(len(content), len(answer), len(explanation)) > MAX_TEXT:
        errors.append(f"লেখা সর্বোচ্চ {MAX_TEXT} অক্ষরের হতে পারে।")

    options = []
    if qtype == "mcq":
        correct = form.get("correct")
        for lab in LABELS:
            text = (form.get(f"opt_{lab}") or "").strip()
            if text:
                options.append((lab, text, lab == correct))
        if len(options) < 2:
            errors.append("MCQ-তে কমপক্ষে ২টি অপশন দিন।")
        elif not any(o[2] for o in options):
            errors.append("সঠিক উত্তর নির্বাচন করুন (অপশনটি ফাঁকা হলে চলবে না)।")

    data = dict(subject=subject, chapter=chapter, topic=topic, qtype=qtype, difficulty=diff,
                marks=marks, content=content, answer=answer, explanation=explanation)
    return data, options, errors


def snapshot(q):
    return json.dumps({
        "subject_id": q.subject_id, "chapter_id": q.chapter_id, "topic_id": q.topic_id,
        "qtype": q.qtype, "difficulty": q.difficulty, "marks": q.marks,
        "content": q.content, "answer": q.answer, "explanation": q.explanation,
        "is_deleted": q.is_deleted,
        "options": [{"label": o.label, "text": o.text, "is_correct": o.is_correct} for o in q.options],
    }, ensure_ascii=False)


def add_version(session, q, user, change_type):
    last = session.execute(select(func.coalesce(func.max(QuestionVersion.version_no), 0))
                           .where(QuestionVersion.question_id == q.id)).scalar()
    session.add(QuestionVersion(question_id=q.id, version_no=last + 1, change_type=change_type,
                                data=snapshot(q), changed_by_id=user.id, changed_by_name=user.full_name))


def apply_data(q, data, options):
    s = data["subject"]
    q.subject_id, q.class_name, q.medium = s.id, s.class_name, s.medium
    q.chapter_id = data["chapter"].id if data["chapter"] else None
    q.topic_id = data["topic"].id if data["topic"] else None
    for k in ("qtype", "difficulty", "marks", "content", "answer", "explanation"):
        setattr(q, k, data[k])
    q.options.clear()
    for lab, text, ok in options:
        q.options.append(QuestionOption(label=lab, text=text, is_correct=ok))
