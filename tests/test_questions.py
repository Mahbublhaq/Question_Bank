from sqlalchemy import select

from app.db import db_manager
from app.models import AuditLog, Chapter, Question, QuestionVersion, Subject
from tests.tests_helpers import seed_subject
from tests.conftest import new_client


def form(subject, **over):
    d = {"_csrf": "tok", "subject_id": subject["subject"], "chapter_id": subject["chapter"], "qtype": "short",
         "difficulty": "easy", "marks": "5", "content": "2x + 5 = 15 হলে x কত?", "answer": "5"}
    d.update(over)
    return d


def create(c, ids, **over):
    return c.post("/questions/new", data=form(ids, **over))


def qid_list(app):
    with app.app_context():
        return [q.id for q in db_manager.get_session("main").execute(select(Question)).scalars().all()]


def test_teacher_creates_question_with_version_and_audit(app):
    ids = seed_subject(app)
    c = new_client(app, "t1", "teacher")
    assert create(c, ids).status_code == 302
    with app.app_context():
        q = db_manager.get_session("main").execute(select(Question)).scalar_one()
        assert q.teacher_code == "t1" and q.class_name == "8"
        assert len(q.versions) == 1
        acts = [a.action for a in db_manager.get_session("logs").execute(select(AuditLog)).scalars()]
        assert "question.created" in acts


def test_mcq_needs_correct_option(app):
    ids = seed_subject(app)
    c = new_client(app, "t1", "teacher")
    r = create(c, ids, qtype="mcq", opt_A="1", opt_B="2")
    assert r.status_code == 400 and qid_list(app) == []
    r = create(c, ids, qtype="mcq", opt_A="1", opt_B="2", correct="B")
    assert r.status_code == 302


def test_chapter_must_match_subject(app):
    ids = seed_subject(app, two=True)
    c = new_client(app, "t1", "teacher")
    r = create(c, ids, chapter_id=ids["other_chapter"])
    assert r.status_code == 400


def test_only_owner_can_edit_or_delete(app):
    ids = seed_subject(app)
    a = new_client(app, "ta", "teacher")
    b = new_client(app, "tb", "teacher")
    create(a, ids)
    qid = qid_list(app)[0]
    assert b.get(f"/questions/{qid}").status_code == 200          # others can view
    assert b.get(f"/questions/{qid}/edit").status_code == 403
    assert b.post(f"/questions/{qid}/edit", data=form(ids, content="hack")).status_code == 403
    assert b.post(f"/questions/{qid}/delete", data={"_csrf": "tok"}).status_code == 403
    assert a.post(f"/questions/{qid}/edit", data=form(ids, content="নতুন")).status_code == 302
    with app.app_context():
        q = db_manager.get_session("main").get(Question, qid)
        assert q.content == "নতুন" and len(q.versions) == 2


def test_admin_override_is_audited(app):
    ids = seed_subject(app)
    t = new_client(app, "ta", "teacher")
    adm = new_client(app, "adm", "admin")
    create(t, ids)
    qid = qid_list(app)[0]
    assert adm.post(f"/questions/{qid}/delete", data={"_csrf": "tok"}).status_code == 302
    with app.app_context():
        row = db_manager.get_session("logs").execute(select(AuditLog).where(AuditLog.action == "question.deleted")).scalar_one()
        assert '"override": true' in row.details
    assert t.get(f"/questions/{qid}").status_code == 404           # soft deleted


def test_search_and_filter(app):
    ids = seed_subject(app)
    c = new_client(app, "t1", "teacher")
    create(c, ids, content="alpha question")
    create(c, ids, content="beta question", qtype="broad")
    assert "alpha" in c.get("/questions/?q=alpha").get_data(as_text=True)
    body = c.get("/questions/?q=alpha").get_data(as_text=True)
    assert "beta" not in body
    assert "beta" in c.get("/questions/?qtype=broad").get_data(as_text=True)


def test_operator_can_view_but_not_create(app):
    ids = seed_subject(app)
    op = new_client(app, "op", "operator")
    assert op.get("/questions/").status_code == 200
    assert op.get("/questions/new").status_code == 403
