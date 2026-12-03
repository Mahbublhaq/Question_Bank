from sqlalchemy import select

from app.db import db_manager
from app.models import Paper, PaperItem
from tests.conftest import make_user, new_client
from tests.test_papers import H, items, open_paper, pid_of, qids, subject_id
from tests.test_submissions import add, make_exam
from tests.tests_helpers import seed_subject


def build(app, who="t1", content="প্রশ্ন এক", exam_kw=None, ids=None, eid=None):
    ids = ids or seed_subject(app)
    eid = eid or make_exam(app, **(exam_kw or {}))
    t = new_client(app, who, "teacher")
    add(t, eid, ids, content=content, marks="2")
    pid = pid_of(open_paper(t, eid, subject_id(app)))
    for q in qids(app)[-1:]:
        t.post(f"/paper/{pid}/add", json={"question_id": q}, headers=H)
    return ids, eid, t, pid


def status(app, pid):
    with app.app_context():
        return db_manager.get_session("main").get(Paper, pid).status


def test_menu_and_dashboard_lead_straight_to_the_page(app):
    seed_subject(app); make_exam(app)
    t = new_client(app, "t1", "teacher")
    dash = t.get("/dashboard").get_data(as_text=True)
    assert "প্রশ্নপত্র বানান" in dash and "/paper/" in dash
    start = t.get("/paper/")
    body = start.get_data(as_text=True)
    assert start.status_code == 200 and "অর্ধবার্ষিক" in body and "Math" in body and "প্রশ্নপত্র বানান" in body


def test_start_page_explains_why_it_is_empty(app):
    make_user(app, "t0", "teacher")                          # no subjects given
    from tests.conftest import login
    c = app.test_client(); login(c, "t0")
    with c.session_transaction() as s:
        s["_csrf"] = "tok"
    assert "Admin আপনাকে এখনো কোনো বিষয় দেননি" in c.get("/paper/").get_data(as_text=True)
    assert "বিষয় দেননি" in c.get("/dashboard").get_data(as_text=True)
    assert "Admin আপনাকে এখনো বিষয় দেননি" in c.get("/exams/").get_data(as_text=True)


def test_send_to_operator_locks_the_paper_and_the_class_operator_sees_it(app):
    ids, eid, t, pid = build(app)
    op = new_client(app, "op", "operator")                   # operator of every class
    page = t.get(f"/paper/{pid}").get_data(as_text=True)
    assert "কম্পিউটার অপারেটরের কাছে পাঠান" in page and "Name op" in page
    assert op.get(f"/paper/{pid}").status_code == 404        # not visible before it is sent
    assert "Name t1" not in op.get("/review/papers").get_data(as_text=True)
    r = t.post(f"/paper/{pid}/send", data={"_csrf": "tok"})
    assert r.status_code == 302 and status(app, pid) == "sent"
    body = op.get("/review/papers").get_data(as_text=True)
    assert "Name t1" in body and "অপারেটরের কাছে পাঠানো হয়েছে" in body and "শ্রেণি 8" in body
    assert op.get(f"/paper/{pid}").status_code == 200 and op.get(f"/paper/{pid}/draft.docx").status_code == 200
    item = items(app, pid)[0][0]
    assert t.post(f"/paper/{pid}/item/{item}/delete", headers=H).status_code == 409      # teacher can no longer change it
    assert op.post(f"/paper/{pid}/item/{item}/delete", headers=H).status_code == 404     # operator cannot edit a teacher's paper
    assert t.post(f"/paper/{pid}/send", data={"_csrf": "tok"}).status_code == 302 and status(app, pid) == "sent"


def test_cannot_send_without_operator_or_without_questions(app):
    ids = seed_subject(app)
    eid = make_exam(app)
    t = new_client(app, "t1", "teacher")
    pid = pid_of(open_paper(t, eid, subject_id(app)))
    t.post(f"/paper/{pid}/send", data={"_csrf": "tok"})
    assert status(app, pid) == "draft"                       # empty paper
    add(t, eid, ids, content="প্রশ্ন")
    t.post(f"/paper/{pid}/add", json={"question_id": qids(app)[0]}, headers=H)
    r = t.post(f"/paper/{pid}/send", data={"_csrf": "tok"}, follow_redirects=True)
    assert status(app, pid) == "draft" and "কোনো কম্পিউটার অপারেটর ঠিক করা নেই" in r.get_data(as_text=True)


def test_operator_of_another_class_does_not_see_it(app):
    ids, eid, t, pid = build(app)
    make_user(app, "op9", "operator")
    from app.services.assignments import set_operator_classes
    from tests.test_assignments import uid
    with app.app_context():
        with db_manager.session_scope("main") as s:
            set_operator_classes(s, uid(app, "op9"), ["9", "10"])
    from tests.conftest import login
    other = app.test_client(); login(other, "op9")
    with other.session_transaction() as s:
        s["_csrf"] = "tok"
    t.post(f"/paper/{pid}/send", data={"_csrf": "tok"})
    assert status(app, pid) == "draft"                       # the only operator has classes 9-10, nobody has class 8
    new_client(app, "opx", "operator")                       # this operator has every class
    t.post(f"/paper/{pid}/send", data={"_csrf": "tok"})
    assert status(app, pid) == "sent"
    assert "Name t1" not in other.get("/review/papers").get_data(as_text=True)
    assert other.get(f"/paper/{pid}").status_code == 404


def test_return_with_comment_lets_the_teacher_fix_and_resend(app):
    ids, eid, t, pid = build(app)
    op = new_client(app, "op", "operator")
    t.post(f"/paper/{pid}/send", data={"_csrf": "tok"})
    op.post(f"/paper/{pid}/return", data={"_csrf": "tok", "comment": ""})
    assert status(app, pid) == "sent"                        # reason is required
    op.post(f"/paper/{pid}/return", data={"_csrf": "tok", "comment": "মান ঠিক করুন"})
    assert status(app, pid) == "returned"
    page = t.get(f"/paper/{pid}").get_data(as_text=True)
    assert "মান ঠিক করুন" in page and "ফেরত দিয়েছেন" in page
    item = items(app, pid)[0][0]
    assert t.post(f"/paper/{pid}/item/{item}/update", headers=H, json={"content": "ঠিক করা", "marks": 3, "qtype": "short"}).get_json()["ok"]
    t.post(f"/paper/{pid}/send", data={"_csrf": "tok"})
    assert status(app, pid) == "sent"


def test_operator_takes_a_teachers_paper_into_the_final_paper(app):
    ids, eid, t1, p1 = build(app)
    t2 = new_client(app, "t2", "teacher")
    add(t2, eid, ids, content="দ্বিতীয় শিক্ষকের প্রশ্ন", marks="4")
    p2 = pid_of(open_paper(t2, eid, subject_id(app)))
    t2.post(f"/paper/{p2}/add", json={"question_id": qids(app)[-1]}, headers=H)
    op = new_client(app, "op", "operator")
    for who, p in ((t1, p1), (t2, p2)):
        who.post(f"/paper/{p}/send", data={"_csrf": "tok"})
    r = op.post(f"/paper/{p1}/use", data={"_csrf": "tok"})
    final = int(r.location.rstrip("/").split("/")[-1])
    assert final not in (p1, p2) and status(app, p1) == "used"
    with app.app_context():
        f = db_manager.get_session("main").get(Paper, final)
        assert f.is_final and len(f.items) >= 1
    # pick single questions from the other teacher's paper
    other_item = items(app, p2)[0][0]
    assert op.post(f"/paper/{final}/add-item", json={"item_id": other_item}, headers=H).get_json()["ok"]
    assert not op.post(f"/paper/{final}/add-item", json={"item_id": other_item}, headers=H).get_json()["ok"]   # no duplicate
    page = op.get(f"/paper/{final}").get_data(as_text=True)
    assert "শিক্ষকদের পেপার (2)" in page and "Name t2" in page
    src = op.get(f"/paper/{final}/source.docx")
    assert src.status_code == 200
    assert t1.get(f"/paper/{final}").status_code == 403       # a teacher cannot open the final paper


def test_add_item_only_from_sent_papers_of_the_same_subject(app):
    ids, eid, t1, p1 = build(app)
    op = new_client(app, "op", "operator")
    final = pid_of(open_paper(op, eid, subject_id(app)))
    item = items(app, p1)[0][0]
    assert not op.post(f"/paper/{final}/add-item", json={"item_id": item}, headers=H).get_json()["ok"]      # not sent yet
    t1.post(f"/paper/{p1}/send", data={"_csrf": "tok"})
    assert op.post(f"/paper/{final}/add-item", json={"item_id": item}, headers=H).get_json()["ok"]
    assert t1.post(f"/paper/{final}/add-item", json={"item_id": item}, headers=H).status_code == 403


def test_review_list_filters_by_class(app):
    ids, eid, t, pid = build(app)
    op = new_client(app, "op", "operator")
    t.post(f"/paper/{pid}/send", data={"_csrf": "tok"})
    assert "Name t1" in op.get("/review/papers?class=8").get_data(as_text=True)
    page = op.get("/review/papers").get_data(as_text=True)
    assert "class=8" in page and "class=9" not in page        # a tab only for the classes that have papers
    assert new_client(app, "t3", "teacher").get("/review/papers").status_code == 403


def test_admin_checklist(app):
    adm = new_client(app, "adm", "admin")
    page = adm.get("/dashboard").get_data(as_text=True)
    assert "শুরু করার ধাপ" in page and "⬜" in page and "এখনো কোনো বিষয় নেই" in page
    seed_subject(app); make_exam(app); new_client(app, "t1", "teacher"); new_client(app, "op", "operator")
    page = adm.get("/dashboard").get_data(as_text=True)
    assert "⬜" not in page and page.count("✅") == 5
    assert "শুরু করার ধাপ" not in new_client(app, "t9", "teacher").get("/dashboard").get_data(as_text=True)
