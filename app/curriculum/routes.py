import csv
import io

from flask import Response, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.auth import login_required, permission_required
from app.curriculum import bp
from app.db import db_manager
from app.models import CLASS_ORDER, MEDIUMS, Chapter, Question, Subject
from app.services.audit import audit
from app.services.curriculum_import import COLUMNS, export_rows, import_curriculum, read_table


@bp.get("/")
@login_required
def index():
    cls, medium = request.args.get("class", ""), request.args.get("medium", "")
    stmt = select(Subject).options(selectinload(Subject.chapters).selectinload(Chapter.topics))
    if cls in CLASS_ORDER:
        stmt = stmt.where(Subject.class_name == cls)
    if medium in MEDIUMS:
        stmt = stmt.where(Subject.medium == medium)
    subjects = db_manager.get_session("main").execute(stmt).scalars().all()
    subjects.sort(key=lambda s: (CLASS_ORDER.index(s.class_name), s.medium, s.group_name, s.name))
    return render_template("curriculum/index.html", subjects=subjects, classes=CLASS_ORDER,
                           mediums=MEDIUMS, sel_class=cls, sel_medium=medium)


@bp.route("/import", methods=["GET", "POST"])
@permission_required("curriculum.manage")
def import_view():
    result = None
    if request.method == "POST":
        f = request.files.get("file")
        if not f or not f.filename:
            flash("ফাইল নির্বাচন করুন।", "error")
        else:
            try:
                rows = read_table(f.filename, f.read())
                with db_manager.session_scope("main") as s:
                    result = import_curriculum(s, rows, (request.form.get("version") or "").strip())
                    if result["error_count"]:
                        s.rollback()
                if result["error_count"] == 0:
                    audit("curriculum.imported", actor=g.user, details={"file": f.filename, **{
                        k: result[k] for k in ("subjects", "chapters", "topics")}})
                    flash("Import সম্পন্ন হয়েছে।", "ok")
            except ValueError as exc:
                flash(str(exc), "error")
            except Exception:  # noqa: BLE001
                flash("ফাইলটি পড়া যায়নি। ফরম্যাট ঠিক আছে কি না দেখুন।", "error")
    return render_template("curriculum/import.html", result=result, columns=COLUMNS)


def _csv_response(rows, filename):
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    return Response("\ufeff" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename={filename}"})


@bp.get("/export.csv")
@permission_required("curriculum.manage")
def export_csv():
    return _csv_response(export_rows(db_manager.get_session("main")), "curriculum.csv")


@bp.get("/sample.csv")
@permission_required("curriculum.manage")
def sample_csv():
    rows = [COLUMNS,
            ["8", "bn", "", "SAMPLE Subject (বদলে দিন)", "2024", "1", "SAMPLE Chapter 1", "SAMPLE Topic A"],
            ["8", "bn", "", "SAMPLE Subject (বদলে দিন)", "2024", "1", "SAMPLE Chapter 1", "SAMPLE Topic B"],
            ["8", "bn", "", "SAMPLE Subject (বদলে দিন)", "2024", "2", "SAMPLE Chapter 2", ""]]
    return _csv_response(rows, "curriculum_template.csv")


@bp.post("/subject/<int:subject_id>/delete")
@permission_required("curriculum.manage")
def subject_delete(subject_id):
    s = db_manager.get_session("main")
    subject = s.get(Subject, subject_id)
    if not subject:
        abort(404)
    used = s.execute(select(func.count()).select_from(Question).where(Question.subject_id == subject_id)).scalar()
    if used:
        flash(f"এই বিষয়ে {used}টি প্রশ্ন আছে, তাই মোছা যাবে না।", "error")
    else:
        label = subject.label
        with db_manager.session_scope("main") as ms:
            ms.delete(subject)
        audit("curriculum.subject_deleted", actor=g.user, target_type="subject", target_id=subject_id,
              details={"label": label})
        flash("বিষয় মোছা হয়েছে।", "ok")
    return redirect(url_for("curriculum.index"))


# ---------------------------------------------------------------- manual editing
from app.models import Topic  # noqa: E402


def _subject_or_404(subject_id):
    subject = db_manager.get_session("main").get(Subject, subject_id)
    if not subject:
        abort(404)
    return subject


@bp.route("/subject/new", methods=["GET", "POST"])
@permission_required("curriculum.manage")
def subject_new():
    f = request.form
    if request.method == "POST":
        cls, medium = f.get("class_name"), f.get("medium")
        name, group, version = (f.get("name") or "").strip(), (f.get("group_name") or "").strip(), (f.get("version") or "").strip()
        s = db_manager.get_session("main")
        if cls not in CLASS_ORDER or medium not in MEDIUMS or not name or len(name) > 150 or len(group) > 40 or len(version) > 20:
            flash("শ্রেণি, Medium ও বিষয়ের নাম ঠিকভাবে দিন।", "error")
        elif s.execute(select(Subject.id).where(Subject.class_name == cls, Subject.medium == medium, Subject.group_name == group,
                                                Subject.name == name, Subject.version == version)).first():
            flash("এই বিষয় আগে থেকেই আছে।", "error")
        else:
            subject = Subject(class_name=cls, medium=medium, group_name=group, name=name, version=version)
            with db_manager.session_scope("main") as ms:
                ms.add(subject)
                ms.flush()
            audit("curriculum.subject_created", actor=g.user, target_type="subject", target_id=subject.id, details={"label": subject.label})
            flash("বিষয় যোগ হয়েছে। এবার অধ্যায় যোগ করুন।", "ok")
            return redirect(url_for("curriculum.subject_edit", subject_id=subject.id))
    return render_template("curriculum/subject_form.html", f=f, classes=CLASS_ORDER, mediums=MEDIUMS)


@bp.get("/subject/<int:subject_id>")
@permission_required("curriculum.manage")
def subject_edit(subject_id):
    return render_template("curriculum/subject_edit.html", subject=_subject_or_404(subject_id))


@bp.post("/subject/<int:subject_id>/rename")
@permission_required("curriculum.manage")
def subject_rename(subject_id):
    subject = _subject_or_404(subject_id)
    name, group = (request.form.get("name") or "").strip(), (request.form.get("group_name") or "").strip()
    if not name or len(name) > 150 or len(group) > 40:
        flash("নাম ঠিকভাবে দিন।", "error")
    else:
        with db_manager.session_scope("main"):
            subject.name, subject.group_name = name, group
        audit("curriculum.subject_renamed", actor=g.user, target_type="subject", target_id=subject.id)
        flash("সংরক্ষিত হয়েছে।", "ok")
    return redirect(url_for("curriculum.subject_edit", subject_id=subject_id))


@bp.post("/subject/<int:subject_id>/chapter/add")
@permission_required("curriculum.manage")
def chapter_add(subject_id):
    subject = _subject_or_404(subject_id)
    name = (request.form.get("name") or "").strip()
    no = (request.form.get("number") or "").strip()
    s = db_manager.get_session("main")
    if not name or len(name) > 250 or (no and not no.isdigit()):
        flash("অধ্যায়ের নাম দিন (নম্বর দিলে সংখ্যা হতে হবে)।", "error")
    elif s.execute(select(Chapter.id).where(Chapter.subject_id == subject.id, Chapter.name == name)).first():
        flash("এই অধ্যায় আগে থেকেই আছে।", "error")
    else:
        number = int(no) if no else len(subject.chapters) + 1
        with db_manager.session_scope("main") as ms:
            ms.add(Chapter(subject_id=subject.id, number=number, name=name))
        audit("curriculum.chapter_added", actor=g.user, target_type="subject", target_id=subject.id, details={"name": name})
        flash("অধ্যায় যোগ হয়েছে।", "ok")
    return redirect(url_for("curriculum.subject_edit", subject_id=subject_id))


def _chapter_or_404(chapter_id):
    chapter = db_manager.get_session("main").get(Chapter, chapter_id)
    if not chapter:
        abort(404)
    return chapter


@bp.post("/chapter/<int:chapter_id>/edit")
@permission_required("curriculum.manage")
def chapter_edit(chapter_id):
    chapter = _chapter_or_404(chapter_id)
    name, no = (request.form.get("name") or "").strip(), (request.form.get("number") or "").strip()
    s = db_manager.get_session("main")
    clash = s.execute(select(Chapter.id).where(Chapter.subject_id == chapter.subject_id, Chapter.name == name,
                                               Chapter.id != chapter.id)).first()
    if not name or len(name) > 250 or (no and not no.isdigit()) or clash:
        flash("নাম ঠিকভাবে দিন (একই নামের আরেকটি অধ্যায় থাকলে হবে না)।", "error")
    else:
        with db_manager.session_scope("main"):
            chapter.name = name
            chapter.number = int(no) if no else chapter.number
        flash("সংরক্ষিত হয়েছে।", "ok")
    return redirect(url_for("curriculum.subject_edit", subject_id=chapter.subject_id))


@bp.post("/chapter/<int:chapter_id>/delete")
@permission_required("curriculum.manage")
def chapter_delete(chapter_id):
    chapter = _chapter_or_404(chapter_id)
    s = db_manager.get_session("main")
    used = s.execute(select(func.count()).select_from(Question).where(Question.chapter_id == chapter.id)).scalar()
    subject_id = chapter.subject_id
    if used:
        flash(f"এই অধ্যায়ে {used}টি প্রশ্ন আছে, তাই মোছা যাবে না।", "error")
    else:
        with db_manager.session_scope("main") as ms:
            ms.delete(chapter)
        audit("curriculum.chapter_deleted", actor=g.user, target_type="chapter", target_id=chapter_id)
        flash("অধ্যায় মোছা হয়েছে।", "ok")
    return redirect(url_for("curriculum.subject_edit", subject_id=subject_id))


@bp.post("/chapter/<int:chapter_id>/topic/add")
@permission_required("curriculum.manage")
def topic_add(chapter_id):
    chapter = _chapter_or_404(chapter_id)
    name = (request.form.get("name") or "").strip()
    s = db_manager.get_session("main")
    if not name or len(name) > 250:
        flash("Topic-এর নাম দিন।", "error")
    elif s.execute(select(Topic.id).where(Topic.chapter_id == chapter.id, Topic.name == name)).first():
        flash("এই Topic আগে থেকেই আছে।", "error")
    else:
        with db_manager.session_scope("main") as ms:
            ms.add(Topic(chapter_id=chapter.id, name=name))
        flash("Topic যোগ হয়েছে।", "ok")
    return redirect(url_for("curriculum.subject_edit", subject_id=chapter.subject_id))


@bp.post("/topic/<int:topic_id>/delete")
@permission_required("curriculum.manage")
def topic_delete(topic_id):
    s = db_manager.get_session("main")
    topic = s.get(Topic, topic_id)
    if not topic:
        abort(404)
    subject_id = topic.chapter.subject_id
    used = s.execute(select(func.count()).select_from(Question).where(Question.topic_id == topic.id)).scalar()
    if used:
        flash(f"এই Topic-এ {used}টি প্রশ্ন আছে, তাই মোছা যাবে না।", "error")
    else:
        with db_manager.session_scope("main") as ms:
            ms.delete(topic)
        flash("Topic মোছা হয়েছে।", "ok")
    return redirect(url_for("curriculum.subject_edit", subject_id=subject_id))
