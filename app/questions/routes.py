import json

from flask import abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import func, or_, select

from app.auth import login_required, permission_required
from app.db import db_manager
from app.models import (CLASS_ORDER, DIFFICULTIES, MEDIUMS, QTYPES, Chapter, Question,
                        QuestionVersion, Subject, Topic)
from app.questions import bp
from app.services.assignments import allowed_subject_ids
from app.services.audit import audit
from app.services.permissions import has_permission
from app.services.question_service import (LABELS, add_version, apply_data, can_edit,
                                            parse_form)

PER_PAGE = 20


def _get_question(qid):
    q = db_manager.get_session("main").get(Question, qid)
    if not q or q.is_deleted:
        abort(404)
    return q


def _form_context(form, errors=None, question=None):
    s = db_manager.get_session("main")
    subjects = s.execute(select(Subject)).scalars().all()
    subjects.sort(key=lambda x: (CLASS_ORDER.index(x.class_name), x.medium, x.group_name, x.name))
    allowed = allowed_subject_ids(s, g.user)
    if allowed is not None:                    # a teacher only sees the subjects the admin gave
        keep = {question.subject_id} if question else set()
        subjects = [x for x in subjects if x.id in allowed or x.id in keep]
    chapters = s.execute(select(Chapter).order_by(Chapter.subject_id, Chapter.number)).scalars().all()
    topics = s.execute(select(Topic).order_by(Topic.chapter_id, Topic.id)).scalars().all()
    return dict(f=form, errors=errors or [], question=question, subjects=subjects, chapters=chapters,
                topics=topics, qtypes=QTYPES, difficulties=DIFFICULTIES, labels=LABELS)


def _form_from_question(q):
    f = {"subject_id": str(q.subject_id), "chapter_id": str(q.chapter_id or ""),
         "topic_id": str(q.topic_id or ""), "qtype": q.qtype, "difficulty": q.difficulty,
         "marks": f"{q.marks:g}", "content": q.content, "answer": q.answer,
         "explanation": q.explanation, "correct": ""}
    for o in q.options:
        f[f"opt_{o.label}"] = o.text
        if o.is_correct:
            f["correct"] = o.label
    return f


@bp.get("/")
@permission_required("questions.view")
def index():
    a = request.args
    stmt = select(Question).where(Question.is_deleted.is_(False))
    if a.get("class") in CLASS_ORDER:
        stmt = stmt.where(Question.class_name == a["class"])
    if a.get("medium") in MEDIUMS:
        stmt = stmt.where(Question.medium == a["medium"])
    if (a.get("subject_id") or "").isdigit():
        stmt = stmt.where(Question.subject_id == int(a["subject_id"]))
    if a.get("qtype") in QTYPES:
        stmt = stmt.where(Question.qtype == a["qtype"])
    if a.get("difficulty") in DIFFICULTIES:
        stmt = stmt.where(Question.difficulty == a["difficulty"])
    if a.get("mine") == "1":
        stmt = stmt.where(Question.teacher_id == g.user.id)
    term = (a.get("q") or "").strip()
    if term:
        stmt = stmt.where(or_(Question.content.contains(term, autoescape=True),
                              Question.teacher_name.contains(term, autoescape=True)))
    s = db_manager.get_session("main")
    total = s.execute(select(func.count()).select_from(stmt.subquery())).scalar()
    page = max(int(a.get("page", 1)) if (a.get("page") or "1").isdigit() else 1, 1)
    items = s.execute(stmt.order_by(Question.id.desc()).limit(PER_PAGE).offset((page - 1) * PER_PAGE)).scalars().all()
    subjects = s.execute(select(Subject)).scalars().all()
    subjects.sort(key=lambda x: (CLASS_ORDER.index(x.class_name), x.medium, x.name))
    base_args = {k: v for k, v in a.items() if k != "page" and v}
    pages = max((total + PER_PAGE - 1) // PER_PAGE, 1)
    return render_template("questions/list.html", items=items, total=total, page=page, pages=pages,
                           base_args=base_args, classes=CLASS_ORDER, mediums=MEDIUMS, qtypes=QTYPES,
                           difficulties=DIFFICULTIES, subjects=subjects, a=a, can_edit=can_edit)


@bp.route("/new", methods=["GET", "POST"])
@permission_required("questions.create")
def new():
    if request.method == "POST":
        s = db_manager.get_session("main")
        data, options, errors = parse_form(s, request.form, allowed_subject_ids(s, g.user))
        if not errors:
            q = Question(teacher_id=g.user.id, teacher_name=g.user.full_name, teacher_code=g.user.user_code,
                         class_name="", medium="", qtype="", difficulty="", marks=0, content="")
            with db_manager.session_scope("main") as ms:
                apply_data(q, data, options)
                ms.add(q)
                ms.flush()
                add_version(ms, q, g.user, "created")
            audit("question.created", actor=g.user, target_type="question", target_id=q.id)
            flash("প্রশ্ন সংরক্ষিত হয়েছে।", "ok")
            return redirect(url_for("questions.view", qid=q.id))
        return render_template("questions/form.html", **_form_context(request.form, errors)), 400
    return render_template("questions/form.html", **_form_context({"qtype": "short", "difficulty": "medium"}))


@bp.get("/<int:qid>")
@permission_required("questions.view")
def view(qid):
    q = _get_question(qid)
    return render_template("questions/view.html", q=q, qtypes=QTYPES, difficulties=DIFFICULTIES,
                           mediums=MEDIUMS, editable=can_edit(g.user, q))


@bp.route("/<int:qid>/edit", methods=["GET", "POST"])
@login_required
def edit(qid):
    q = _get_question(qid)
    if not can_edit(g.user, q):
        abort(403)
    if request.method == "POST":
        s = db_manager.get_session("main")
        allowed = allowed_subject_ids(s, g.user)
        if allowed is not None:
            allowed = allowed | {q.subject_id}        # keeping the old subject is always fine
        data, options, errors = parse_form(s, request.form, allowed)
        if errors:
            return render_template("questions/form.html", **_form_context(request.form, errors, q)), 400
        with db_manager.session_scope("main") as ms:
            apply_data(q, data, options)
            ms.flush()
            add_version(ms, q, g.user, "edited")
        audit("question.edited", actor=g.user, target_type="question", target_id=q.id,
              details={"override": q.teacher_id != g.user.id})
        flash("প্রশ্ন আপডেট হয়েছে।", "ok")
        return redirect(url_for("questions.view", qid=q.id))
    return render_template("questions/form.html", **_form_context(_form_from_question(q), [], q))


@bp.post("/<int:qid>/delete")
@login_required
def delete(qid):
    q = _get_question(qid)
    if not can_edit(g.user, q):
        abort(403)
    with db_manager.session_scope("main") as ms:
        q.is_deleted = True
        ms.flush()
        add_version(ms, q, g.user, "deleted")
    audit("question.deleted", actor=g.user, target_type="question", target_id=q.id,
          details={"override": q.teacher_id != g.user.id})
    flash("প্রশ্নটি মুছে ফেলা হয়েছে।", "ok")
    return redirect(url_for("questions.index"))


@bp.get("/<int:qid>/history")
@permission_required("questions.view")
def history(qid):
    q = _get_question(qid)
    versions = db_manager.get_session("main").execute(
        select(QuestionVersion).where(QuestionVersion.question_id == qid)
        .order_by(QuestionVersion.version_no.desc())).scalars().all()
    rows = [(v, json.loads(v.data)) for v in versions]
    return render_template("questions/history.html", q=q, rows=rows)
