import pytest
from sqlalchemy import select

from app.db import db_manager
from app.models import Question, Subject
from app.services.assignments import parse_classes
from tests.conftest import make_user, new_client
from tests.test_submissions import add, make_exam
from tests.tests_helpers import seed_subject


@pytest.mark.parametrize("text, expected", [
    ("1-6", ["1", "2", "3", "4", "5", "6"]), ("KG, 1-3, 8", ["KG", "1", "2", "3", "8"]),
    ("8, 8, 7", ["7", "8"]), ("", []),
])
def test_parse_classes(text, expected):
    assert parse_classes(text) == (expected, None)


@pytest.mark.parametrize("bad", ["6-1", "13", "abc", "1-x"])
def test_parse_classes_rejects_bad_input(bad):
    assert parse_classes(bad)[1]


def uid(app, code):
    from app.models import User
    with app.app_context():
        return db_manager.get_session("main").execute(select(User).where(User.user_code == code)).scalar_one().id


def sid(app, name="Math"):
    with app.app_context():
        return db_manager.get_session("main").execute(select(Subject).where(Subject.name == name)).scalar_one().id


def q_data(ids, **o):
    d = {"_csrf": "tok", "subject_id": ids["subject"], "qtype": "short", "difficulty": "easy", "marks": "5", "content": "x"}
    d.update(o)
    return d


def test_teacher_without_subjects_cannot_add(app):
    ids = seed_subject(app)
    make_user(app, "t0", "teacher")                       # created by hand: no subjects assigned
    from tests.conftest import login
    c = app.test_client(); login(c, "t0")
    with c.session_transaction() as s:
        s["_csrf"] = "tok"
    r = c.post("/questions/new", data=q_data(ids))
    assert r.status_code == 400 and "অনুমতি আপনার নেই" in r.get_data(as_text=True)
    assert "Math" not in c.get("/questions/new").get_data(as_text=True).split("<select name=\"subject_id\"")[1].split("</select>")[0]


def test_admin_assigns_subject_then_teacher_can_add(app):
    ids = seed_subject(app)
    make_user(app, "t0", "teacher")
    adm = new_client(app, "adm", "admin")
    t_id = uid(app, "t0")
    assert adm.get(f"/admin/users/{t_id}/assign").status_code == 200
    r = adm.post(f"/admin/users/{t_id}/assign", data={"_csrf": "tok", "subject_ids": [ids["subject"]]})
    assert r.status_code == 302
    from tests.conftest import login
    c = app.test_client(); login(c, "t0")
    with c.session_transaction() as s:
        s["_csrf"] = "tok"
    assert c.post("/questions/new", data=q_data(ids)).status_code == 302


def test_teacher_cannot_add_for_unassigned_subject_even_by_direct_post(app):
    ids = seed_subject(app, two=True)
    t = new_client(app, "t1", "teacher")
    physics = sid(app, "Physics")
    from app.services.assignments import set_teacher_subjects
    with app.app_context():
        with db_manager.session_scope("main") as s:
            set_teacher_subjects(s, uid(app, "t1"), {int(ids["subject"])})      # only Math
    ok = t.post("/questions/new", data=q_data(ids))
    bad = t.post("/questions/new", data=q_data(ids, subject_id=str(physics)))
    assert ok.status_code == 302 and bad.status_code == 400


def test_submission_form_also_respects_assignment(app):
    ids = seed_subject(app, two=True)
    eid = make_exam(app, class_name="9")
    t = new_client(app, "t1", "teacher")
    from app.services.assignments import set_teacher_subjects
    with app.app_context():
        with db_manager.session_scope("main") as s:
            set_teacher_subjects(s, uid(app, "t1"), {int(ids["subject"])})       # Math is class 8, exam is class 9
    r = add(t, eid, ids, subject_id=str(sid(app, "Physics")), chapter_id=ids["other_chapter"])
    assert r.status_code == 400


def test_only_assigned_admin_can_assign_and_not_for_other_roles(app):
    ids = seed_subject(app)
    t = new_client(app, "t1", "teacher")
    assert t.get(f"/admin/users/{uid(app, 't1')}/assign").status_code == 403
    adm = new_client(app, "adm", "admin")
    hd = make_user(app, "head", "head_teacher")
    assert adm.get(f"/admin/users/{uid(app, 'head')}/assign").status_code == 302      # no assignment for this role


def test_operator_classes_and_exam_visibility(app):
    seed_subject(app)
    make_user(app, "op", "operator")
    adm = new_client(app, "adm", "admin")
    adm.post(f"/admin/users/{uid(app, 'op')}/assign", data={"_csrf": "tok", "classes": "1-6"})
    bad = adm.post(f"/admin/users/{uid(app, 'op')}/assign", data={"_csrf": "tok", "classes": "6-1"})
    assert "ঠিক নয়" in bad.get_data(as_text=True)
    e5, e8 = make_exam(app, name="Class five exam", class_name="5"), make_exam(app, name="Class eight exam", class_name="8")
    from tests.conftest import login
    op = app.test_client(); login(op, "op")
    with op.session_transaction() as s:
        s["_csrf"] = "tok"
    body = op.get("/exams/").get_data(as_text=True)
    assert "Class five exam" in body and "Class eight exam" not in body
    assert op.post(f"/exams/{e8}/toggle", data={"_csrf": "tok"}).status_code == 403
    assert op.post(f"/exams/{e5}/toggle", data={"_csrf": "tok"}).status_code == 302
    r = op.post("/exams/new", data={"_csrf": "tok", "name": "X", "class_name": "9", "medium": "bn"})
    assert r.status_code == 200 and "দায়িত্বের শ্রেণি" in r.get_data(as_text=True)
    assert op.post("/exams/new", data={"_csrf": "tok", "name": "Okay", "class_name": "3", "medium": "bn"}).status_code == 302


def test_teacher_sees_only_exams_of_his_subjects(app):
    ids = seed_subject(app)                                # Math, class 8 bn
    make_exam(app, name="Eight exam", class_name="8"); make_exam(app, name="Nine exam", class_name="9")
    t = new_client(app, "t1", "teacher")
    body = t.get("/exams/").get_data(as_text=True)
    assert "Eight exam" in body and "Nine exam" not in body
