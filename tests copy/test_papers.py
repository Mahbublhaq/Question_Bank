import io

from docx import Document
from sqlalchemy import select

from app.db import db_manager
from app.models import Paper, PaperItem, Question
from tests.conftest import make_user, mock_gemini, new_client
from tests.test_review import decide
from tests.test_submissions import add, make_exam, subs
from tests.tests_helpers import seed_subject

H = {"X-CSRF-Token": "tok"}


def subject_id(app):
    from app.models import Subject
    with app.app_context():
        return db_manager.get_session("main").execute(select(Subject)).scalars().first().id


def open_paper(c, eid, sid, final=False):
    data = {"_csrf": "tok", "exam_id": str(eid), "subject_id": str(sid)}
    return c.post("/paper/open", data=data)


def pid_of(r):
    return int(r.location.rstrip("/").split("/")[-1])


def qids(app):
    with app.app_context():
        return [q.id for q in db_manager.get_session("main").execute(select(Question).order_by(Question.id)).scalars()]


def items(app, pid):
    with app.app_context():
        return db_manager.get_session("main").get(Paper, pid).items and [
            (i.id, i.qtype, i.content, i.marks, i.source_question_id, i.source_teacher_code) for i in
            db_manager.get_session("main").get(Paper, pid).items]


def world(app):
    ids, eid = seed_subject(app), make_exam(app)
    t = new_client(app, "t1", "teacher")
    add(t, eid, ids, content="প্রশ্ন এক", marks="2")
    add(t, eid, ids, content="MCQ প্রশ্ন", qtype="mcq", marks="1", opt_A="ক১", opt_B="খ২", correct="A")
    return ids, eid, t, subject_id(app)


def test_teacher_gets_a_private_draft_paper(app):
    ids, eid, t, sid = world(app)
    page = t.get(f"/paper/exam/{eid}")
    assert page.status_code == 200 and "নিজের খসড়া প্রশ্নপত্র" in page.get_data(as_text=True)
    r = open_paper(t, eid, sid)
    pid = pid_of(r)
    assert open_paper(t, eid, sid).location.endswith(f"/paper/{pid}")                # same paper again
    body = t.get(f"/paper/{pid}").get_data(as_text=True)
    assert "Question Paper Set" in body and "Download Draft" in body and "এডুকেয়ার AI Assistant" in body
    assert "এডুকেয়ার আইডিয়াল স্কুল অ্যান্ড কলেজ" in body                            # school name from the sketch
    other = new_client(app, "t2", "teacher")
    assert other.get(f"/paper/{pid}").status_code == 404                            # private
    assert other.post(f"/paper/{pid}/add", json={"question_id": qids(app)[0]}, headers=H).status_code == 404


def test_roles_that_cannot_open_papers(app):
    ids, eid, t, sid = world(app)
    assert new_client(app, "adm", "admin").get(f"/paper/exam/{eid}").status_code == 403
    assert new_client(app, "hd", "head_teacher").get(f"/paper/exam/{eid}").status_code == 403


def test_add_from_bank_makes_an_independent_copy(app):
    ids, eid, t, sid = world(app)
    pid = pid_of(open_paper(t, eid, sid))
    q1, q2 = qids(app)
    assert t.post(f"/paper/{pid}/add", json={"question_id": q1}, headers=H).get_json()["ok"]
    assert not t.post(f"/paper/{pid}/add", json={"question_id": q1}, headers=H).get_json()["ok"]      # no duplicates
    t.post(f"/paper/{pid}/add", json={"question_id": q2}, headers=H)
    item_id = items(app, pid)[0][0]
    r = t.post(f"/paper/{pid}/item/{item_id}/update", headers=H,
               json={"content": "বদলানো প্রশ্ন", "marks": 5, "qtype": "short", "options": {}, "stimulus": "", "answer": ""})
    assert r.get_json()["ok"]
    with app.app_context():
        assert db_manager.get_session("main").get(Question, q1).content == "প্রশ্ন এক"           # the bank is untouched
    assert items(app, pid)[0][2] == "বদলানো প্রশ্ন" and items(app, pid)[0][4] == q1               # original id kept


def test_question_of_another_subject_is_refused(app):
    ids = seed_subject(app, two=True)
    eid = make_exam(app)
    t = new_client(app, "t1", "teacher")
    from app.models import Subject
    with app.app_context():
        physics = db_manager.get_session("main").execute(select(Subject).where(Subject.name == "Physics")).scalar_one().id
        math = db_manager.get_session("main").execute(select(Subject).where(Subject.name == "Math")).scalar_one().id
    add(t, eid, ids, content="গণিত প্রশ্ন")
    pid = pid_of(open_paper(t, eid, math))
    # a question of another subject can never be added to this paper
    with app.app_context():
        with db_manager.session_scope("main") as s:
            other = Question(teacher_id=1, teacher_name="x", teacher_code="x", subject_id=physics, class_name="9", medium="bn",
                             qtype="short", difficulty="easy", marks=1, content="পদার্থ")
            s.add(other); s.flush(); oid = other.id
    assert not t.post(f"/paper/{pid}/add", json={"question_id": oid}, headers=H).get_json()["ok"]


def test_sections_numbering_and_marks_formula(app):
    ids, eid, t, sid = world(app)
    pid = pid_of(open_paper(t, eid, sid))
    for q in qids(app):
        t.post(f"/paper/{pid}/add", json={"question_id": q}, headers=H)
    html = t.get(f"/paper/{pid}/sheet").get_data(as_text=True)
    assert "১। বহুনির্বাচনি প্রশ্ন" in html and "২। সংক্ষিপ্ত প্রশ্ন" in html           # MCQ first, as in the sketch
    assert "১×১=১" in html and "১×২=২" in html                                       # count × marks = total
    assert "১)" in html and "ক)" in html and "পূর্ণমান: ৩" in html and "শ্রেণি: ৮" in html
    assert "ক) ক১" in html                                                           # MCQ options in one row
    assert html.index("বহুনির্বাচনি") < html.index("সংক্ষিপ্ত")


def test_custom_reorder_delete_header(app):
    ids, eid, t, sid = world(app)
    pid = pid_of(open_paper(t, eid, sid))
    for q in qids(app):
        t.post(f"/paper/{pid}/add", json={"question_id": q}, headers=H)
    assert t.post(f"/paper/{pid}/add-custom", headers=H, json={"qtype": "short", "content": "নিজের লেখা", "marks": 3}).get_json()["ok"]
    assert not t.post(f"/paper/{pid}/add-custom", headers=H, json={"qtype": "bad", "content": "x", "marks": 3}).get_json()["ok"]
    assert not t.post(f"/paper/{pid}/add-custom", headers=H, json={"qtype": "short", "content": "x", "marks": -4}).get_json()["ok"]
    rows = items(app, pid)
    short = [r for r in rows if r[1] == "short"]
    t.post(f"/paper/{pid}/reorder", headers=H, json={"order": [short[1][0], short[0][0]]})
    assert [r[2] for r in items(app, pid) if r[1] == "short"][0] == "নিজের লেখা"
    t.post(f"/paper/{pid}/item/{short[0][0]}/delete", headers=H)
    assert len(items(app, pid)) == 2
    assert t.post(f"/paper/{pid}/header", headers=H, json={"school_name": "আমার স্কুল", "title": "বার্ষিক", "duration": "২ ঘণ্টা",
                                                         "full_marks": "50", "instructions": "সব প্রশ্নের উত্তর দাও"}).get_json()["ok"]
    html = t.get(f"/paper/{pid}/sheet").get_data(as_text=True)
    assert "আমার স্কুল" in html and "পূর্ণমান: ৫০" in html and "সময়: ২ ঘণ্টা" in html and "সব প্রশ্নের উত্তর দাও" in html
    assert not t.post(f"/paper/{pid}/header", headers=H, json={"full_marks": "abc"}).get_json()["ok"]


def test_changes_need_the_csrf_header(app):
    ids, eid, t, sid = world(app)
    pid = pid_of(open_paper(t, eid, sid))
    assert t.post(f"/paper/{pid}/add", json={"question_id": qids(app)[0]}).status_code == 400


def test_final_paper_starts_with_selected_questions_and_keeps_the_teacher(app):
    ids, eid, t, sid = world(app)
    t.post(f"/submissions/exam/{eid}/submit-all", data={"_csrf": "tok"})
    op = new_client(app, "op", "operator")
    decide(op, subs(app)[0][0], "select")
    page = op.get(f"/paper/exam/{eid}")
    assert "চূড়ান্ত প্রশ্নপত্র" in page.get_data(as_text=True)
    pid = pid_of(open_paper(op, eid, sid))
    rows = items(app, pid)
    assert len(rows) == 1 and rows[0][5] == "t1"                                      # teacher attribution is kept
    decide(op, subs(app)[1][0], "select")
    r = op.post(f"/paper/{pid}/add-selected", headers=H).get_json()
    assert r["ok"] and r["added"] == 1 and len(items(app, pid)) == 2
    assert op.post(f"/paper/{pid}/add-selected", headers=H).get_json()["added"] == 0


def test_final_paper_needs_the_operators_class(app):
    ids, eid, t, sid = world(app)
    make_user(app, "op2", "operator")                                                 # no class assigned
    from tests.conftest import login
    op2 = app.test_client(); login(op2, "op2")
    with op2.session_transaction() as s:
        s["_csrf"] = "tok"
    assert op2.get(f"/paper/exam/{eid}").status_code == 403
    assert op2.post("/paper/open", data={"_csrf": "tok", "exam_id": str(eid), "subject_id": str(sid)}).status_code == 403


def test_teacher_cannot_open_a_subject_not_given_to_him(app):
    ids, eid, t, sid = world(app)
    from app.services.assignments import set_teacher_subjects
    from tests.test_assignments import uid
    with app.app_context():
        with db_manager.session_scope("main") as s:
            set_teacher_subjects(s, uid(app, "t1"), set())
    assert t.post("/paper/open", data={"_csrf": "tok", "exam_id": str(eid), "subject_id": str(sid)}).status_code == 403


def text_of(data):
    doc = Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs] + [c.text for tb in doc.tables for row in tb.rows for c in row.cells]
    return "\n".join(parts), doc


def test_word_download_and_confidential_source_report(app):
    ids, eid, t, sid = world(app)
    t.post(f"/submissions/exam/{eid}/submit-all", data={"_csrf": "tok"})
    op = new_client(app, "op", "operator")
    for s in subs(app):
        decide(op, s[0], "select")
    pid = pid_of(open_paper(op, eid, sid))
    op.post(f"/paper/{pid}/item/{items(app, pid)[0][0]}/update", headers=H,
            json={"content": "$\\ce{H2SO4}$ কী?", "marks": 2, "qtype": "short", "options": {}, "stimulus": "উদ্দীপক লেখা"})
    r = op.get(f"/paper/{pid}/draft.docx")
    assert r.status_code == 200 and "wordprocessingml" in r.mimetype
    text, doc = text_of(r.data)
    assert "এডুকেয়ার আইডিয়াল স্কুল অ্যান্ড কলেজ" in text and "H₂SO₄ কী?" in text and "উদ্দীপক লেখা" in text
    assert "বহুনির্বাচনি প্রশ্ন" in text and "DRAFT" in doc.sections[0].header.paragraphs[0].text
    assert "Name t1" not in text and "(t1)" not in text                               # student version has no teacher names
    src, sdoc = text_of(op.get(f"/paper/{pid}/source.docx").data)
    assert "Name t1" in src and "t1" in src and "গোপনীয়" in sdoc.sections[0].header.paragraphs[0].text
    assert t.get(f"/paper/{pid}/source.docx").status_code in (403, 404)               # a teacher cannot get it
    own = pid_of(open_paper(t, eid, sid))
    assert t.get(f"/paper/{own}/source.docx").status_code == 404                      # not for personal drafts


def test_ai_assistant(app, monkeypatch):
    calls = mock_gemini(monkeypatch, "সংশোধিত প্রশ্ন: $x^2$ কত?")
    t = new_client(app, "t1", "teacher")
    r = t.post("/ai/ask", json={"prompt": "বানান ঠিক করো: সমিকরণ"}, headers=H)
    assert r.get_json() == {"ok": True, "text": "সংশোধিত প্রশ্ন: $x^2$ কত?"}
    import json
    sent = json.loads(calls[0][2])["contents"][0]["parts"][0]["text"]
    assert "এডুকেয়ার AI Assistant" in sent and "সমিকরণ" in sent                      # the rules plus the teacher's request
    assert calls[0][1]["x-goog-api-key"] == "test-key"
    assert not t.post("/ai/ask", json={"prompt": "  "}, headers=H).get_json()["ok"]
    assert t.post("/ai/ask", json={"prompt": "x" * 5000}, headers=H).status_code == 400
    assert new_client(app, "hd", "head_teacher").post("/ai/ask", json={"prompt": "hi"}, headers=H).status_code == 403
    assert new_client(app, "adm", "admin").post("/ai/ask", json={"prompt": "hi"}, headers=H).status_code == 403


def test_ai_daily_limit_and_missing_key(app, monkeypatch):
    mock_gemini(monkeypatch)
    app.config["AI_USER_DAILY_LIMIT"] = 1
    t = new_client(app, "t1", "teacher")
    assert t.post("/ai/ask", json={"prompt": "এক"}, headers=H).status_code == 200
    r = t.post("/ai/ask", json={"prompt": "দুই"}, headers=H)
    assert r.status_code == 429 and "সর্বোচ্চ 1বার" in r.get_json()["error"]
    app.config["AI_USER_DAILY_LIMIT"], app.config["GEMINI_API_KEY"] = 10, ""
    assert "চালু করা নেই" in t.post("/ai/ask", json={"prompt": "তিন"}, headers=H).get_json()["error"]


def test_ai_never_changes_anything_and_text_is_not_stored(app, monkeypatch):
    mock_gemini(monkeypatch, "উত্তর")
    ids, eid, t, sid = world(app)
    before = qids(app)
    t.post("/ai/ask", json={"prompt": "গোপন লেখা এখানে"}, headers=H)
    assert qids(app) == before
    from app.models import AuditLog
    with app.app_context():
        logs = " ".join((a.details or "") for a in db_manager.get_session("logs").execute(select(AuditLog)).scalars())
    assert "গোপন লেখা" not in logs
