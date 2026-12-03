"""Phase 6: the operator compares every teacher's submission and decides."""
from flask import abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import func, select

from app.auth import permission_required
from app.db import db_manager
from app.models import (CLASS_ORDER, DIFFICULTIES, MEDIUMS, PAPER_STATUS, QTYPES, SUBMISSION_STATUS, Exam, Paper,
                        Question, Subject, Submission, SubmissionComment)
from app.review import bp
from app.services.assignments import can_access_class
from app.services.audit import audit
from app.services.duplicates import find_duplicates
from app.services.submission_service import item_for_export

PERM = "submissions.review"
ACTIONS = {"select": "selected", "reject": "rejected", "review": "under_review",
           "return": "returned", "reset": "submitted"}


def _exam(exam_id):
    s = db_manager.get_session("main")
    exam = s.get(Exam, exam_id)
    if not exam:
        abort(404)
    if not can_access_class(s, g.user, exam.class_name):
        abort(403)                      # an operator only works on the classes the admin gave
    return exam


@bp.get("/exam/<int:exam_id>")
@permission_required(PERM)
def exam_view(exam_id):
    exam = _exam(exam_id)
    s = db_manager.get_session("main")
    subjects = s.execute(select(Subject).where(Subject.class_name == exam.class_name, Subject.medium == exam.medium)
                         .order_by(Subject.group_name, Subject.name)).scalars().all()
    counts = dict(s.execute(select(Question.subject_id, func.count()).join(Submission, Submission.question_id == Question.id)
                            .where(Submission.exam_id == exam.id, Submission.status != "draft")
                            .group_by(Question.subject_id)).all())
    raw = request.args.get("subject_id", "")
    subject = next((x for x in subjects if str(x.id) == raw), None) or \
        next((x for x in subjects if counts.get(x.id)), None) or (subjects[0] if subjects else None)
    subs, groups, dups, selected_marks, selected_n = [], [], {}, 0, 0
    if subject:
        subs = s.execute(select(Submission).join(Question, Submission.question_id == Question.id)
                         .where(Submission.exam_id == exam.id, Submission.status != "draft", Question.subject_id == subject.id)
                         .order_by(Question.chapter_id, Submission.id)).scalars().all()
        items = {x.id: item_for_export(x) for x in subs}
        dups = find_duplicates([(sid, it["content"]) for sid, it in items.items()])
        order = {x.id: n + 1 for n, x in enumerate(subs)}
        by_chapter = {}
        for x in subs:
            name = x.question.chapter.name if x.question.chapter else "অধ্যায় ঠিক করা নেই"
            by_chapter.setdefault(name, []).append((x, items[x.id]))
            if x.status == "selected":
                selected_n += 1
                selected_marks += x.question.marks
        groups = list(by_chapter.items())
    return render_template("review/exam.html", exam=exam, subjects=subjects, counts=counts, subject=subject,
                           groups=groups, dups=dups, order={x.id: n + 1 for n, x in enumerate(subs)},
                           selected_n=selected_n, selected_marks=selected_marks, statuses=SUBMISSION_STATUS,
                           qtypes=QTYPES, difficulties=DIFFICULTIES, mediums=MEDIUMS)


@bp.post("/<int:sid>/decide")
@permission_required(PERM)
def decide(sid):
    s = db_manager.get_session("main")
    sub = s.get(Submission, sid)
    if not sub:
        abort(404)
    _exam(sub.exam_id)
    action = request.form.get("action", "")
    comment = (request.form.get("comment") or "").strip()[:1000]
    back = redirect(url_for("review.exam_view", exam_id=sub.exam_id, subject_id=sub.question.subject_id) + f"#s{sub.id}")
    if action not in ACTIONS or sub.status == "draft":
        abort(400)
    if action == "return" and not comment:
        flash("ফেরত পাঠানোর কারণ লিখুন, যাতে শিক্ষক বুঝতে পারেন কী ঠিক করতে হবে।", "error")
        return back
    with db_manager.session_scope("main") as ms:
        sub.status = ACTIONS[action]
        if action in ("return", "select", "reject"):
            sub.revision_requested = False
        if comment:
            ms.add(SubmissionComment(submission_id=sub.id, author_id=g.user.id, author_name=g.user.full_name,
                                     kind="review", body=comment))
    audit(f"review.{action}", actor=g.user, target_type="submission", target_id=sub.id,
          details={"exam_id": sub.exam_id, "teacher": sub.teacher_code})
    flash({"select": "প্রশ্ন নির্বাচিত হয়েছে।", "reject": "প্রশ্ন বাদ দেওয়া হয়েছে।", "return": "শিক্ষকের কাছে ফেরত পাঠানো হয়েছে।",
           "review": "যাচাই চলছে হিসেবে চিহ্নিত।", "reset": "আবার 'জমা দেওয়া' অবস্থায় আনা হয়েছে।"}[action], "ok")
    return back


@bp.get("/papers")
@permission_required(PERM)
def papers():
    """Question papers the teachers sent, for the classes of this operator."""
    s = db_manager.get_session("main")
    rows = [p for p in s.execute(select(Paper).where(Paper.is_final.is_(False), Paper.status.in_(("sent", "used", "returned")))
                                 .order_by(Paper.id.desc())).scalars() if can_access_class(s, g.user, p.exam.class_name)]
    present = sorted({p.exam.class_name for p in rows}, key=CLASS_ORDER.index)
    chosen = request.args.get("class", "")
    if chosen in present:
        rows = [p for p in rows if p.exam.class_name == chosen]
    pending = sum(1 for p in rows if p.status == "sent")
    return render_template("review/papers.html", rows=rows, present=present, chosen=chosen, pending=pending,
                           paper_status=PAPER_STATUS, mediums=MEDIUMS)
