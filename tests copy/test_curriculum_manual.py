from sqlalchemy import func, select

from app.db import db_manager
from app.models import Chapter, Subject, Topic
from tests.conftest import new_client
from tests.test_questions import create as create_question
from tests.tests_helpers import seed_subject


def counts(app):
    with app.app_context():
        s = db_manager.get_session("main")
        return tuple(s.execute(select(func.count()).select_from(m)).scalar() for m in (Subject, Chapter, Topic))


def test_add_subject_chapter_topic_by_hand(app):
    adm = new_client(app, "adm", "admin")
    r = adm.post("/curriculum/subject/new", data={"_csrf": "tok", "class_name": "6", "medium": "bn", "name": "বিজ্ঞান"})
    assert r.status_code == 302 and counts(app) == (1, 0, 0)
    sid = r.location.rstrip("/").split("/")[-1]
    adm.post(f"/curriculum/subject/{sid}/chapter/add", data={"_csrf": "tok", "name": "জীবজগৎ", "number": "1"})
    with app.app_context():
        cid = db_manager.get_session("main").execute(select(Chapter.id)).scalar_one()
    adm.post(f"/curriculum/chapter/{cid}/topic/add", data={"_csrf": "tok", "name": "কোষ"})
    assert counts(app) == (1, 1, 1)
    assert "জীবজগৎ" in adm.get(f"/curriculum/subject/{sid}").get_data(as_text=True)


def test_duplicates_and_bad_input_are_refused(app):
    adm = new_client(app, "adm", "admin")
    data = {"_csrf": "tok", "class_name": "6", "medium": "bn", "name": "বিজ্ঞান"}
    adm.post("/curriculum/subject/new", data=data)
    adm.post("/curriculum/subject/new", data=data)                                   # duplicate
    adm.post("/curriculum/subject/new", data={**data, "class_name": "99"})           # bad class
    assert counts(app)[0] == 1


def test_rename_edit_and_delete(app):
    adm = new_client(app, "adm", "admin")
    sid = adm.post("/curriculum/subject/new", data={"_csrf": "tok", "class_name": "7", "medium": "en", "name": "Sci"}).location.split("/")[-1]
    adm.post(f"/curriculum/subject/{sid}/rename", data={"_csrf": "tok", "name": "Science", "group_name": ""})
    adm.post(f"/curriculum/subject/{sid}/chapter/add", data={"_csrf": "tok", "name": "Matter"})
    with app.app_context():
        assert db_manager.get_session("main").get(Subject, int(sid)).name == "Science"
        cid = db_manager.get_session("main").execute(select(Chapter.id)).scalar_one()
    adm.post(f"/curriculum/chapter/{cid}/edit", data={"_csrf": "tok", "name": "Matter and Energy", "number": "2"})
    adm.post(f"/curriculum/chapter/{cid}/delete", data={"_csrf": "tok"})
    assert counts(app) == (1, 0, 0)


def test_chapter_with_questions_cannot_be_deleted(app):
    ids = seed_subject(app)
    t = new_client(app, "t1", "teacher")
    create_question(t, ids)
    adm = new_client(app, "adm", "admin")
    adm.post(f"/curriculum/chapter/{ids['chapter']}/delete", data={"_csrf": "tok"})
    assert counts(app)[1] == 1


def test_teacher_and_operator_cannot_edit_curriculum(app):
    ids = seed_subject(app)
    for code, role in (("t1", "teacher"), ("op", "operator")):
        c = new_client(app, code, role)
        assert c.get("/curriculum/subject/new").status_code == 403
        assert c.get(f"/curriculum/subject/{ids['subject']}").status_code == 403
