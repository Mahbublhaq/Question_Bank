import io

from flask import (abort, current_app, flash, g, redirect, render_template, request,
                   send_file, url_for)
from sqlalchemy import select

from app.auth import permission_required
from app.db import db_manager
from app.models import (EDITABLE_STATUSES, MEDIUMS, QTYPES, DIFFICULTIES, SUBMISSION_STATUS, Exam,
                        Question, Submission, SubmissionComment)
from app.questions.routes import _form_context
from app.services.assignments import allowed_subject_ids
from app.services.audit import audit
from app.services.docx_export import build_teacher_draft
from app.services.question_service import add_version, apply_data, parse_form
from app.services.submission_service import exam_accepts, item_for_export, submit_submission
from app.submissions import bp

PERM = "questions.create"   # teachers (and super admin)


def _exam(exam_id):
    exam = db_manager.get_session("main").get(Exam, exam_id)
    if not exam:
        abort(404)
    return exam


def _my_submission(sid):
    sub = db_manager.get_session("main").get(Submission, sid)
    if not sub or sub.teacher_id != g.user.id:
        abort(404)            # never reveal other teachers' submissions
    return sub


def _my_submissions(exam_id):
    return db_manager.get_session("main").execute(
        select(Submission).where(Submission.exam_id == exam_id, Submission.teacher_id == g.user.id)
        .order_by(Submission.id)).scalars().all()


def _back(exam_id):
    return redirect(url_for("submissions.mine", exam_id=exam_id))


@bp.get("/exam/<int:exam_id>")
@permission_required(PERM)
def mine(exam_id):
    exam = _exam(exam_id)
    subs = _my_submissions(exam_id)
    s = db_manager.get_session("main")
    used = {x.question_id for x in subs}
    own = s.execute(select(Question).where(
        Question.teacher_id == g.user.id, Question.is_deleted.is_(False),
        Question.class_name == exam.class_name, Question.medium == exam.medium)
        .order_by(Question.id.desc())).scalars().all()
    allowed = allowed_subject_ids(s, g.user)
    candidates = [q for q in own if q.id not in used and (allowed is None or q.subject_id in allowed)]
    return render_template("submissions/exam.html", exam=exam, subs=subs, candidates=candidates,
                           closed_reason=exam_accepts(exam), statuses=SUBMISSION_STATUS, mediums=MEDIUMS,
                           qtypes=QTYPES, difficulties=DIFFICULTIES, editable=EDITABLE_STATUSES,
                           total_marks=sum(x.question.marks for x in subs))


@bp.route("/exam/<int:exam_id>/new", methods=["GET", "POST"])
@permission_required(PERM)
def new_question(exam_id):
    exam = _exam(exam_id)
    err = exam_accepts(exam)
    if err:
        flash(err, "error")
        return _back(exam_id)

    def context(form, errors=None):
        ctx = _form_context(form, errors)
        ctx["subjects"] = [x for x in ctx["subjects"] if x.class_name == exam.class_name and x.medium == exam.medium]
        sids = {x.id for x in ctx["subjects"]}
        ctx["chapters"] = [c for c in ctx["chapters"] if c.subject_id in sids]
        cids = {c.id for c in ctx["chapters"]}
        ctx["topics"] = [t for t in ctx["topics"] if t.chapter_id in cids]
        return ctx

    if request.method == "POST":
        s = db_manager.get_session("main")
        data, options, errors = parse_form(s, request.form, allowed_subject_ids(s, g.user))
        subject = data["subject"]
        if subject and (subject.class_name != exam.class_name or subject.medium != exam.medium):
            errors.append("এই পরীক্ষার শ্রেণি ও Medium-এর বিষয় নির্বাচন করুন।")
        if not errors:
            q = Question(teacher_id=g.user.id, teacher_name=g.user.full_name, teacher_code=g.user.user_code,
                         class_name="", medium="", qtype="", difficulty="", marks=0, content="")
            sub = Submission(exam_id=exam.id, teacher_id=g.user.id, teacher_name=g.user.full_name,
                             teacher_code=g.user.user_code, status="draft")
            with db_manager.session_scope("main") as ms:
                apply_data(q, data, options)
                ms.add(q)
                ms.flush()
                add_version(ms, q, g.user, "created")
                sub.question_id = q.id
                ms.add(sub)
                ms.flush()
            audit("submission.added", actor=g.user, target_type="submission", target_id=sub.id,
                  details={"exam_id": exam.id, "question_id": q.id})
            flash("প্রশ্ন খসড়া হিসেবে যোগ হয়েছে। প্রস্তুত হলে 'জমা দিন' চাপুন।", "ok")
            return _back(exam_id)
        return render_template("questions/form.html", exam=exam, **context(request.form, errors)), 400
    return render_template("questions/form.html", exam=exam, **context({"qtype": "short", "difficulty": "medium"}))


@bp.post("/exam/<int:exam_id>/add-existing")
@permission_required(PERM)
def add_existing(exam_id):
    exam = _exam(exam_id)
    err = exam_accepts(exam)
    s = db_manager.get_session("main")
    qid = request.form.get("question_id", "")
    q = s.get(Question, int(qid)) if qid.isdigit() else None
    if err:
        flash(err, "error")
    elif not q or q.is_deleted or q.teacher_id != g.user.id:
        flash("প্রশ্নটি পাওয়া যায়নি।", "error")
    elif q.class_name != exam.class_name or q.medium != exam.medium:
        flash("প্রশ্নটি এই পরীক্ষার শ্রেণি বা Medium-এর নয়।", "error")
    elif s.execute(select(Submission.id).where(Submission.exam_id == exam.id, Submission.question_id == q.id)).first():
        flash("প্রশ্নটি আগেই যোগ করা হয়েছে।", "error")
    else:
        sub = Submission(exam_id=exam.id, question_id=q.id, teacher_id=g.user.id,
                         teacher_name=g.user.full_name, teacher_code=g.user.user_code, status="draft")
        with db_manager.session_scope("main") as ms:
            ms.add(sub)
            ms.flush()
        audit("submission.added", actor=g.user, target_type="submission", target_id=sub.id,
              details={"exam_id": exam.id, "question_id": q.id})
        flash("প্রশ্ন খসড়া হিসেবে যোগ হয়েছে।", "ok")
    return _back(exam_id)


@bp.post("/<int:sid>/submit")
@permission_required(PERM)
def submit(sid):
    sub = _my_submission(sid)
    with db_manager.session_scope("main"):
        err = submit_submission(sub)
    if err:
        flash(err, "error")
    else:
        audit("submission.submitted", actor=g.user, target_type="submission", target_id=sub.id)
        flash("প্রশ্ন জমা দেওয়া হয়েছে।", "ok")
    return _back(sub.exam_id)


@bp.post("/exam/<int:exam_id>/submit-all")
@permission_required(PERM)
def submit_all(exam_id):
    _exam(exam_id)
    done, last_err = 0, None
    for sub in _my_submissions(exam_id):
        if sub.status not in EDITABLE_STATUSES:
            continue
        with db_manager.session_scope("main"):
            err = submit_submission(sub)
        if err:
            last_err = err
        else:
            done += 1
            audit("submission.submitted", actor=g.user, target_type="submission", target_id=sub.id)
    if done:
        flash(f"{done}টি প্রশ্ন জমা দেওয়া হয়েছে।", "ok")
    if last_err:
        flash(last_err, "error")
    if not done and not last_err:
        flash("জমা দেওয়ার মতো কোনো খসড়া নেই।", "error")
    return _back(exam_id)


@bp.post("/<int:sid>/remove")
@permission_required(PERM)
def remove(sid):
    sub = _my_submission(sid)
    if sub.status not in EDITABLE_STATUSES:
        flash("জমা দেওয়া প্রশ্ন সরানো যায় না। সংশোধনের অনুরোধ পাঠান।", "error")
        return _back(sub.exam_id)
    exam_id = sub.exam_id
    with db_manager.session_scope("main") as ms:
        ms.delete(sub)          # only the link is removed; the question stays in the bank
    audit("submission.removed", actor=g.user, target_type="submission", target_id=sid)
    flash("তালিকা থেকে সরানো হয়েছে (প্রশ্নভান্ডারে প্রশ্নটি থাকছে)।", "ok")
    return _back(exam_id)


@bp.post("/<int:sid>/revision")
@permission_required(PERM)
def revision(sid):
    sub = _my_submission(sid)
    note = (request.form.get("note") or "").strip()[:1000]
    if sub.status not in ("submitted", "under_review"):
        flash("এই প্রশ্নের জন্য সংশোধনের অনুরোধ পাঠানো যায় না।", "error")
    elif not note:
        flash("কী সংশোধন চান তা লিখুন।", "error")
    else:
        with db_manager.session_scope("main") as ms:
            sub.revision_requested = True
            ms.add(SubmissionComment(submission_id=sub.id, author_id=g.user.id,
                                     author_name=g.user.full_name, kind="revision_request", body=note))
        audit("submission.revision_requested", actor=g.user, target_type="submission", target_id=sub.id)
        flash("সংশোধনের অনুরোধ Operator-এর কাছে পাঠানো হয়েছে।", "ok")
    return _back(sub.exam_id)


@bp.get("/exam/<int:exam_id>/draft.docx")
@permission_required(PERM)
def draft_docx(exam_id):
    exam = _exam(exam_id)
    items = [item_for_export(x) for x in _my_submissions(exam_id)]
    data = build_teacher_draft(current_app.config["SCHOOL_NAME"], exam, g.user.full_name, g.user.user_code, items)
    audit("submission.docx_downloaded", actor=g.user, target_type="exam", target_id=exam.id)
    return send_file(io.BytesIO(data), as_attachment=True,
                     download_name=f"draft_exam{exam.id}_{g.user.user_code}.docx",
                     mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
