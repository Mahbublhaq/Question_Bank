from sqlalchemy import func, select

from app.db import db_manager
from app.models import Question, Submission
from tests.conftest import make_user, new_client
from tests.test_ocr import counts, save_form
from tests.test_submissions import make_exam
from tests.tests_helpers import seed_subject


def test_bulk_page_has_three_cards_and_an_add_button(app):
    seed_subject(app)
    t = new_client(app, "t1", "teacher")
    body = t.get("/ocr/bulk").get_data(as_text=True)
    assert body.count('class="card qcard"') == 4            # 3 real cards + the template copy
    assert 'id="add-card"' in body and "q2_content" in body and "__I__" in body


def test_bulk_save_skips_blank_cards_and_adds_many(app):
    ids = seed_subject(app)
    t = new_client(app, "t1", "teacher")
    form = save_form(ids, n=5, q1_content="প্রশ্ন খ")
    form.update({"q2_include": "1", "q2_content": "", "q3_include": "1", "q3_content": "তৃতীয়", "q3_qtype": "short",
                 "q4_include": "1", "q4_content": "", "q4_qtype": "short"})
    assert t.post("/ocr/save", data=form).status_code == 302
    assert counts(app) == (3, 0)                             # q0, q1, q3 saved; blank q2 and q4 skipped


def test_bulk_for_an_exam_creates_drafts(app):
    ids, eid = seed_subject(app), make_exam(app)
    t = new_client(app, "t1", "teacher")
    assert t.get(f"/ocr/bulk?exam_id={eid}").status_code == 200
    t.post("/ocr/save", data=save_form(ids, eid))
    assert counts(app) == (2, 2)


def test_nothing_ticked_and_filled_is_an_error(app):
    ids = seed_subject(app)
    t = new_client(app, "t1", "teacher")
    form = {"_csrf": "tok", "count": "2", "subject_id": ids["subject"], "q0_include": "1", "q1_include": "1"}
    r = t.post("/ocr/save", data=form)
    assert r.status_code == 400 and "কমপক্ষে একটি" in r.get_data(as_text=True)


def test_ocr_save_respects_subject_assignment(app):
    ids = seed_subject(app)
    make_user(app, "t0", "teacher")                          # no subject assigned
    from tests.conftest import login
    c = app.test_client(); login(c, "t0")
    with c.session_transaction() as s:
        s["_csrf"] = "tok"
    r = c.post("/ocr/save", data=save_form(ids))
    assert r.status_code == 400 and counts(app) == (0, 0)
