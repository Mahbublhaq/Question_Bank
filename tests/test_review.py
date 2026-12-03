from sqlalchemy import select

from app.db import db_manager
from app.models import Submission
from app.services.duplicates import find_duplicates, similarity
from tests.conftest import make_user, new_client
from tests.test_submissions import add, make_exam, subs
from tests.tests_helpers import seed_subject


def decide(op, sid, action, comment=""):
    return op.post(f"/review/{sid}/decide", data={"_csrf": "tok", "action": action, "comment": comment})


def setup_two_teachers(app, contents=("২x + ৫ = ১৫ হলে x এর মান কত?", "x² − ৯ = ০ সমীকরণটি সমাধান কর")):
    ids, eid = seed_subject(app), make_exam(app)
    a, b = new_client(app, "ta", "teacher"), new_client(app, "tb", "teacher")
    add(a, eid, ids, content=contents[0]); add(b, eid, ids, content=contents[1])
    add(a, eid, ids, content="খসড়া যা জমা হয়নি")
    for who in (a, b):
        who.post(f"/submissions/exam/{eid}/submit-all", data={"_csrf": "tok"})
    with app.app_context():                                   # one of ta's questions stays a draft
        draft = db_manager.get_session("main").execute(select(Submission).where(Submission.teacher_code == "ta").order_by(Submission.id.desc())).scalars().first()
        with db_manager.session_scope("main"):
            draft.status = "draft"
    return ids, eid, a, b


def test_similarity_helpers():
    assert similarity("২x + ৫ = ১৫ হলে x এর মান কত?", "২x+৫=১৫ হলে x-এর মান কত") > 0.8
    assert similarity("বাংলাদেশের রাজধানী কী?", "সালোকসংশ্লেষণ কাকে বলে?") < 0.5
    assert find_duplicates([(1, "abc def"), (2, "abc  def!"), (3, "zzz")]).keys() == {1, 2}


def test_operator_sees_all_teachers_but_no_drafts(app):
    ids, eid, a, b = setup_two_teachers(app)
    op = new_client(app, "op", "operator")
    body = op.get(f"/review/exam/{eid}").get_data(as_text=True)
    assert "Name ta" in body and "Name tb" in body and "(ta)" in body       # name and ID of each teacher
    assert "২x + ৫ = ১৫" in body and "x² − ৯" in body and "খসড়া যা জমা হয়নি" not in body


def test_select_reject_and_locking(app):
    ids, eid, a, b = setup_two_teachers(app)
    op = new_client(app, "op", "operator")
    s1, s2 = [x[0] for x in subs(app) if x[1] == "submitted"][:2]
    assert decide(op, s1, "select").status_code == 302
    assert decide(op, s2, "reject", "দরকার নেই").status_code == 302
    st = {x[0]: x[1] for x in subs(app)}
    assert st[s1] == "selected" and st[s2] == "rejected"
    assert "নির্বাচিত: <strong>1টি" in op.get(f"/review/exam/{eid}").get_data(as_text=True)
    with app.app_context():
        qid = db_manager.get_session("main").get(Submission, s1).question_id
    assert a.get(f"/questions/{qid}/edit").status_code == 403               # selected question stays locked


def test_return_needs_comment_then_teacher_can_fix_and_resubmit(app):
    ids, eid, a, b = setup_two_teachers(app)
    op = new_client(app, "op", "operator")
    sid = [x[0] for x in subs(app) if x[2] == "ta" and x[1] == "submitted"][0]
    decide(op, sid, "return")                                                # no comment -> refused
    assert dict((x[0], x[1]) for x in subs(app))[sid] == "submitted"
    decide(op, sid, "return", "বানান ঠিক করুন")
    assert dict((x[0], x[1]) for x in subs(app))[sid] == "returned"
    page = a.get(f"/submissions/exam/{eid}").get_data(as_text=True)
    assert "বানান ঠিক করুন" in page and "সংশোধনের জন্য ফেরত" in page
    with app.app_context():
        qid = db_manager.get_session("main").get(Submission, sid).question_id
    assert a.get(f"/questions/{qid}/edit").status_code == 200                # unlocked again
    a.post(f"/submissions/{sid}/submit", data={"_csrf": "tok"})
    assert dict((x[0], x[1]) for x in subs(app))[sid] == "submitted"


def test_duplicates_are_flagged(app):
    ids, eid, a, b = setup_two_teachers(app, ("২x + ৫ = ১৫ হলে x এর মান কত?", "২x+৫=১৫ হলে x-এর মান কত?"))
    op = new_client(app, "op", "operator")
    body = op.get(f"/review/exam/{eid}").get_data(as_text=True)
    assert "একই রকম প্রশ্ন" in body and "% মিল" in body


def test_only_the_operators_own_classes(app):
    ids, eid, a, b = setup_two_teachers(app)
    make_user(app, "op2", "operator")                          # no classes assigned
    from tests.conftest import login
    op2 = app.test_client(); login(op2, "op2")
    with op2.session_transaction() as s:
        s["_csrf"] = "tok"
    assert op2.get(f"/review/exam/{eid}").status_code == 403
    sid = subs(app)[0][0]
    assert decide(op2, sid, "select").status_code == 403


def test_teachers_and_admin_cannot_review_and_bad_action_is_refused(app):
    ids, eid, a, b = setup_two_teachers(app)
    adm = new_client(app, "adm", "admin")
    sid = subs(app)[0][0]
    assert a.get(f"/review/exam/{eid}").status_code == 403 and adm.get(f"/review/exam/{eid}").status_code == 403
    assert a.post(f"/review/{sid}/decide", data={"_csrf": "tok", "action": "select"}).status_code == 403
    op = new_client(app, "op", "operator")
    assert decide(op, sid, "destroy").status_code == 400


def test_review_actions_are_audited(app):
    ids, eid, a, b = setup_two_teachers(app)
    op = new_client(app, "op", "operator")
    decide(op, subs(app)[0][0], "select")
    from app.models import AuditLog
    with app.app_context():
        acts = [x.action for x in db_manager.get_session("logs").execute(select(AuditLog)).scalars()]
    assert "review.select" in acts
