"""Rules for teacher submissions."""
import json
from datetime import datetime, timezone

from app.models import EDITABLE_STATUSES, LOCKED_STATUSES
from app.services.question_service import snapshot
from app.services.timeutil import as_utc


def exam_accepts(exam, now=None):
    """Returns an error message, or None if the exam accepts submissions."""
    now = now or datetime.now(timezone.utc)
    if not exam.is_open:
        return "পরীক্ষাটি এখন প্রশ্ন জমা নিচ্ছে না।"
    deadline = as_utc(exam.deadline)
    if deadline and now > deadline:
        return "জমা দেওয়ার সময়সীমা শেষ হয়ে গেছে।"
    return None


def build_snapshot_dict(q):
    data = json.loads(snapshot(q))
    data.update(subject_label=q.subject.label,
                chapter_name=q.chapter.name if q.chapter else "",
                topic_name=q.topic.name if q.topic else "",
                class_name=q.class_name, medium=q.medium,
                teacher_name=q.teacher_name, teacher_code=q.teacher_code)
    return data


def item_for_export(sub):
    """Locked submissions use their frozen snapshot, others use the live question."""
    if sub.status in LOCKED_STATUSES and sub.snapshot:
        data = json.loads(sub.snapshot)
    else:
        data = build_snapshot_dict(sub.question)
    data["status"] = sub.status
    return data


def submit_submission(sub, now=None):
    """Freeze a copy of the question and mark the submission as submitted."""
    now = now or datetime.now(timezone.utc)
    err = exam_accepts(sub.exam, now)
    if err:
        return err
    if sub.status not in EDITABLE_STATUSES:
        return "এই প্রশ্ন আগেই জমা হয়ে গেছে।"
    if sub.question.is_deleted:
        return "প্রশ্নটি মুছে ফেলা হয়েছে।"
    sub.snapshot = json.dumps(build_snapshot_dict(sub.question), ensure_ascii=False)
    sub.status = "submitted"
    sub.submitted_at = now
    sub.revision_requested = False
    return None
