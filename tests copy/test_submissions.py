import io
from datetime import datetime, timedelta, timezone

from docx import Document
from sqlalchemy import select

from app.db import db_manager
from app.models import Exam, Question, Submission
from tests.conftest import new_client
from tests.tests_helpers import seed_subject


def make_exam(app, **over):
    vals = dict(name="অর্ধবার্ষিক", class_name="8", medium="bn", is_open=True, created_by_id=1, created_by_name="x")
    vals.update(over)
    with app.app_context():
        with db_manager.session_scope("main") as s:
            e = Exam(**vals)
            s.add(e); s.flush()
            return e.id


def q_form(ids, **over):
    d = {"_csrf": "tok", "subject_id": ids["subject"], "chapter_id": ids["chapter"], "qtype": "short",
         "difficulty": "easy", "marks": "5", "content": "প্রশ্ন এক", "answer": "উত্তর"}
    d.update(over)
    return d


def add(c, exam_id, ids, **over):
    return c.post(f"/submissions/exam/{exam_id}/new", data=q_form(ids, **over))


def subs(app):
    with app.app_context():
        return [(s.id, s.status, s.teacher_code) for s in db_manager.get_session("main").execute(select(Submission)).scalars()]


def test_operator_creates_exam_teacher_cannot(app):
    seed_subject(app)                     # the teacher needs a subject of class 8 to see a class 8 exam
    op = new_client(app, "op", "operator")
    t = new_client(app, "t1", "teacher")
    assert t.post("/exams/new", data={"_csrf": "tok", "name": "X", "class_name": "8", "medium": "bn"}).status_code == 403
    r = op.post("/exams/new", data={"_csrf": "tok", "name": "Half yearly", "class_name": "8", "medium": "bn",
                                    "deadline": "2099-01-01T10:00"})
    assert r.status_code == 302
    assert "Half yearly" in t.get("/exams/").get_data(as_text=True)


def test_past_deadline_is_rejected_when_creating_exam(app):
    op = new_client(app, "op", "operator")
    r = op.post("/exams/new", data={"_csrf": "tok", "name": "Old", "class_name": "8", "medium": "bn",
                                    "deadline": "2001-01-01T10:00"})
    assert r.status_code == 200 and "অতীতের" in r.get_data(as_text=True)


def test_teacher_adds_draft_then_submits_with_snapshot(app):
    ids, eid = seed_subject(app), make_exam(app)
    t = new_client(app, "t1", "teacher")
    assert add(t, eid, ids).status_code == 302
    sid, status, _ = subs(app)[0]
    assert status == "draft"
    assert t.post(f"/submissions/{sid}/submit", data={"_csrf": "tok"}).status_code == 302
    with app.app_context():
        sub = db_manager.get_session("main").get(Submission, sid)
        assert sub.status == "submitted" and "প্রশ্ন এক" in sub.snapshot and sub.submitted_at


def test_submitted_question_is_locked_for_owner_but_admin_can_override(app):
    ids, eid = seed_subject(app), make_exam(app)
    t = new_client(app, "t1", "teacher")
    adm = new_client(app, "adm", "admin")
    add(t, eid, ids)
    sid = subs(app)[0][0]
    with app.app_context():
        qid = db_manager.get_session("main").get(Submission, sid).question_id
    assert t.get(f"/questions/{qid}/edit").status_code == 200       # draft: editable
    t.post(f"/submissions/{sid}/submit", data={"_csrf": "tok"})
    assert t.get(f"/questions/{qid}/edit").status_code == 403       # locked after submit
    assert t.post(f"/questions/{qid}/delete", data={"_csrf": "tok"}).status_code == 403
    assert adm.get(f"/questions/{qid}/edit").status_code == 200     # moderator override


def test_subject_must_match_exam_class(app):
    ids = seed_subject(app, two=True)
    eid = make_exam(app)
    with app.app_context():
        from app.models import Subject
        other_subject = db_manager.get_session("main").execute(select(Subject).where(Subject.name == "Physics")).scalar_one().id
    t = new_client(app, "t1", "teacher")
    r = add(t, eid, ids, subject_id=str(other_subject), chapter_id=ids["other_chapter"])
    assert r.status_code == 400 and subs(app) == []


def test_closed_exam_and_deadline_block_adding_and_submitting(app):
    ids = seed_subject(app)
    t = new_client(app, "t1", "teacher")
    closed = make_exam(app, is_open=False)
    add(t, closed, ids)
    assert subs(app) == []
    live = make_exam(app)
    add(t, live, ids)
    sid = subs(app)[0][0]
    with app.app_context():                                          # deadline passes
        with db_manager.session_scope("main"):
            db_manager.get_session("main").get(Exam, live).deadline = datetime.now(timezone.utc) - timedelta(hours=1)
    t.post(f"/submissions/{sid}/submit", data={"_csrf": "tok"})
    assert subs(app)[0][1] == "draft"


def test_remove_draft_keeps_question_but_submitted_cannot_be_removed(app):
    ids, eid = seed_subject(app), make_exam(app)
    t = new_client(app, "t1", "teacher")
    add(t, eid, ids); add(t, eid, ids, content="দ্বিতীয়")
    (s1, _, _), (s2, _, _) = subs(app)
    t.post(f"/submissions/{s1}/remove", data={"_csrf": "tok"})
    t.post(f"/submissions/{s2}/submit", data={"_csrf": "tok"})
    t.post(f"/submissions/{s2}/remove", data={"_csrf": "tok"})
    assert [x[0] for x in subs(app)] == [s2]
    with app.app_context():
        assert len(db_manager.get_session("main").execute(select(Question)).scalars().all()) == 2


def test_submit_all_and_revision_request(app):
    ids, eid = seed_subject(app), make_exam(app)
    t = new_client(app, "t1", "teacher")
    add(t, eid, ids); add(t, eid, ids, content="দ্বিতীয়")
    t.post(f"/submissions/exam/{eid}/submit-all", data={"_csrf": "tok"})
    assert {x[1] for x in subs(app)} == {"submitted"}
    sid = subs(app)[0][0]
    t.post(f"/submissions/{sid}/revision", data={"_csrf": "tok", "note": "বানান ঠিক করতে হবে"})
    with app.app_context():
        sub = db_manager.get_session("main").get(Submission, sid)
        assert sub.revision_requested and sub.comments[0].body == "বানান ঠিক করতে হবে"


def test_other_teacher_cannot_touch_my_submission(app):
    ids, eid = seed_subject(app), make_exam(app)
    a = new_client(app, "ta", "teacher")
    b = new_client(app, "tb", "teacher")
    add(a, eid, ids)
    sid = subs(app)[0][0]
    assert b.post(f"/submissions/{sid}/submit", data={"_csrf": "tok"}).status_code == 404
    assert b.post(f"/submissions/{sid}/remove", data={"_csrf": "tok"}).status_code == 404
    assert subs(app)[0][1] == "draft"


def test_add_existing_own_question(app):
    ids, eid1, eid2 = seed_subject(app), make_exam(app), make_exam(app, name="দ্বিতীয় পরীক্ষা")
    t = new_client(app, "t1", "teacher")
    add(t, eid1, ids)
    with app.app_context():
        qid = db_manager.get_session("main").execute(select(Question)).scalar_one().id
    t.post(f"/submissions/exam/{eid2}/add-existing", data={"_csrf": "tok", "question_id": str(qid)})
    assert len(subs(app)) == 2
    t.post(f"/submissions/exam/{eid2}/add-existing", data={"_csrf": "tok", "question_id": str(qid)})
    assert len(subs(app)) == 2                                        # no duplicates


def test_docx_contains_only_my_questions(app):
    ids, eid = seed_subject(app), make_exam(app)
    a = new_client(app, "ta", "teacher")
    b = new_client(app, "tb", "teacher")
    add(a, eid, ids, content="আমার গোপন প্রশ্ন", qtype="mcq", opt_A="১", opt_B="২", correct="B")
    add(b, eid, ids, content="অন্যজনের প্রশ্ন")
    r = a.get(f"/submissions/exam/{eid}/draft.docx")
    assert r.status_code == 200 and "wordprocessingml" in r.mimetype
    doc = Document(io.BytesIO(r.data))
    text = "\n".join(p.text for p in doc.paragraphs) + "\n".join(c.text for t in doc.tables for row in t.rows for c in row.cells)
    assert "আমার গোপন প্রশ্ন" in text and "Name ta" in text and "অন্যজনের" not in text
    assert "B. ২" in text and "DRAFT" in doc.sections[0].header.paragraphs[0].text


def test_operator_cannot_open_teacher_submission_pages(app):
    eid = make_exam(app)
    op = new_client(app, "op", "operator")
    assert op.get(f"/submissions/exam/{eid}").status_code == 403
    assert op.get("/exams/").status_code == 200
