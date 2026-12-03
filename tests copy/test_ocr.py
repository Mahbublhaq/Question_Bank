import json

import pytest
from sqlalchemy import func, select

from app.db import db_manager
from app.models import AiUsage, Question, Submission
from app.services import ocr_service
from tests.conftest import new_client
from tests.test_submissions import make_exam, subs
from tests.tests_helpers import seed_subject

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 200


def gemini_body(questions):
    text = json.dumps({"questions": questions}, ensure_ascii=False)
    return json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]}).encode()


SAMPLE = [
    {"content": "$\\ce{H2SO4}$ একটি কী?", "type": "mcq", "marks": 1,
     "options": ["ক) অ্যাসিড", "খ) ক্ষার", "গ) লবণ", "ঘ) গ্যাস"], "correct": "A", "answer": ""},
    {"content": "$x^2 = 9$ হলে x কত?", "type": "short", "marks": None, "options": [], "correct": None, "answer": "৩"},
]


class Fake:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def __call__(self, url, headers, body, timeout=90):
        self.calls.append((url, headers, body))
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]


@pytest.fixture()
def fake(monkeypatch):
    f = Fake((200, gemini_body(SAMPLE)))
    monkeypatch.setattr(ocr_service, "default_transport", f)
    return f


def upload(c, files=None, exam_id=None):
    data = {"_csrf": "tok", "files": files if files is not None else [(__import__("io").BytesIO(PNG), "q.png")]}
    if exam_id:
        data["exam_id"] = str(exam_id)
    return c.post("/ocr/", data=data, content_type="multipart/form-data")


def counts(app):
    with app.app_context():
        s = db_manager.get_session("main")
        return s.execute(select(func.count()).select_from(Question)).scalar(), s.execute(select(func.count()).select_from(Submission)).scalar()


def save_form(ids, exam_id=None, n=2, **over):
    d = {"_csrf": "tok", "count": str(n), "subject_id": ids["subject"], "chapter_id": ids["chapter"], "default_marks": "2",
         "q0_include": "1", "q0_content": "প্রশ্ন ক", "q0_qtype": "mcq", "q0_difficulty": "easy", "q0_marks": "1",
         "q0_opt_A": "এক", "q0_opt_B": "দুই", "q0_correct": "B",
         "q1_include": "1", "q1_content": "প্রশ্ন খ", "q1_qtype": "short", "q1_difficulty": "medium", "q1_marks": ""}
    if exam_id:
        d["exam_id"] = str(exam_id)
    d.update(over)
    return d


def test_parse_questions_cleans_labels_and_maps_answer():
    q = ocr_service.parse_questions(json.dumps({"questions": SAMPLE}))
    assert q[0]["options"] == {"A": "অ্যাসিড", "B": "ক্ষার", "C": "লবণ", "D": "গ্যাস"} and q[0]["correct"] == "A"
    assert q[1]["qtype"] == "short" and q[1]["marks"] is None and q[1]["answer"] == "৩"


def test_parse_handles_code_fences_and_garbage():
    assert len(ocr_service.parse_questions("```json\n" + json.dumps({"questions": SAMPLE}) + "\n```")) == 2
    with pytest.raises(ocr_service.OcrError):
        ocr_service.parse_questions("this is not json")


def test_upload_shows_review_and_saves_nothing(app, fake):
    seed_subject(app)
    t = new_client(app, "t1", "teacher")
    r = upload(t)
    body = r.get_data(as_text=True)
    assert r.status_code == 200 and "2টি প্রশ্ন পাওয়া গেছে" in body and "H2SO4" in body
    assert counts(app) == (0, 0)                                   # OCR never saves by itself
    assert fake.calls[0][1]["x-goog-api-key"] == "test-key"
    with app.app_context():
        usage = db_manager.get_session("logs").execute(select(AiUsage)).scalar_one()
        assert usage.ok and usage.questions == 2 and usage.user_id


def test_save_creates_questions_and_drafts_for_exam(app, fake):
    ids, eid = seed_subject(app), make_exam(app)
    t = new_client(app, "t1", "teacher")
    r = t.post("/ocr/save", data=save_form(ids, eid))
    assert r.status_code == 302 and counts(app) == (2, 2)
    assert {s[1] for s in subs(app)} == {"draft"}
    with app.app_context():
        qs = db_manager.get_session("main").execute(select(Question).order_by(Question.id)).scalars().all()
        assert qs[0].qtype == "mcq" and [o.label for o in qs[0].options if o.is_correct] == ["B"]
        assert qs[1].marks == 2.0                                   # default marks filled in
        assert len(qs[0].versions) == 1 and qs[0].teacher_code == "t1"


def test_save_without_exam_goes_to_bank_only(app, fake):
    ids = seed_subject(app)
    t = new_client(app, "t1", "teacher")
    assert t.post("/ocr/save", data=save_form(ids)).status_code == 302
    assert counts(app) == (2, 0)


def test_save_is_all_or_nothing_and_keeps_the_text(app, fake):
    ids = seed_subject(app)
    t = new_client(app, "t1", "teacher")
    r = t.post("/ocr/save", data=save_form(ids, q1_marks="", default_marks=""))     # question 2 has no marks at all
    body = r.get_data(as_text=True)
    assert r.status_code == 400 and "প্রশ্ন 2" in body and "প্রশ্ন ক" in body
    assert counts(app) == (0, 0)


def test_unchecked_questions_are_skipped(app, fake):
    ids = seed_subject(app)
    t = new_client(app, "t1", "teacher")
    f = save_form(ids)
    del f["q1_include"]
    t.post("/ocr/save", data=f)
    assert counts(app) == (1, 0)


def test_exam_subject_must_match(app, fake):
    ids = seed_subject(app, two=True)
    eid = make_exam(app)
    with app.app_context():
        from app.models import Subject
        other = db_manager.get_session("main").execute(select(Subject).where(Subject.name == "Physics")).scalar_one().id
    t = new_client(app, "t1", "teacher")
    r = t.post("/ocr/save", data=save_form(ids, eid, subject_id=str(other), chapter_id=""))
    assert r.status_code == 400 and counts(app) == (0, 0)


def test_fake_image_is_rejected_before_calling_google(app, fake):
    t = new_client(app, "t1", "teacher")
    import io
    r = upload(t, [(io.BytesIO(b"just text pretending to be an image"), "x.png")])
    assert "সমর্থিত নয়" in r.get_data(as_text=True) and fake.calls == []


def test_too_many_files(app, fake):
    t = new_client(app, "t1", "teacher")
    import io
    r = upload(t, [(io.BytesIO(PNG), f"{i}.png") for i in range(6)])
    assert "সর্বোচ্চ 5টি" in r.get_data(as_text=True) and fake.calls == []


def test_rate_limited_model_falls_back_to_next(app, monkeypatch):
    f = Fake((429, b"{}"), (200, gemini_body(SAMPLE)))
    monkeypatch.setattr(ocr_service, "default_transport", f)
    seed_subject(app)
    t = new_client(app, "t1", "teacher")
    assert "2টি প্রশ্ন পাওয়া গেছে" in upload(t).get_data(as_text=True)
    assert "gemini-3.5-flash:" in f.calls[0][0] and "flash-lite" in f.calls[1][0]


def test_all_models_limited_gives_friendly_message(app, monkeypatch):
    f = Fake((429, b"{}"))
    monkeypatch.setattr(ocr_service, "default_transport", f)
    t = new_client(app, "t1", "teacher")
    body = upload(t).get_data(as_text=True)
    assert "সীমা শেষ" in body
    with app.app_context():
        assert db_manager.get_session("logs").execute(select(AiUsage.ok)).scalar_one() is False


def test_bad_api_key_message_does_not_leak_key(app, monkeypatch):
    monkeypatch.setattr(ocr_service, "default_transport", Fake((400, b'{"error":{"message":"API key not valid"}}')))
    t = new_client(app, "t1", "teacher")
    body = upload(t).get_data(as_text=True)
    assert "API key ঠিক নেই" in body and "test-key" not in body


def test_daily_user_limit(app, fake):
    app.config["OCR_USER_DAILY_LIMIT"] = 1
    seed_subject(app)
    t = new_client(app, "t1", "teacher")
    upload(t)
    body = upload(t).get_data(as_text=True)
    assert "সর্বোচ্চ 1বার" in body and len(fake.calls) == 1


def test_not_configured_shows_setup_help(app, fake):
    app.config["GEMINI_API_KEY"] = ""
    t = new_client(app, "t1", "teacher")
    body = upload(t).get_data(as_text=True)
    assert "GEMINI_API_KEY" in body and fake.calls == []


def test_operator_cannot_use_ocr(app, fake):
    op = new_client(app, "op", "operator")
    assert op.get("/ocr/").status_code == 403


def test_closed_exam_redirects(app, fake):
    eid = make_exam(app, is_open=False)
    t = new_client(app, "t1", "teacher")
    r = t.get(f"/ocr/?exam_id={eid}")
    assert r.status_code == 302 and fake.calls == []


def test_form_pages_load_math_tools(app):
    ids = seed_subject(app)
    t = new_client(app, "t1", "teacher")
    body = t.get("/questions/new").get_data(as_text=True)
    assert 'id="sym-toolbar"' in body and "katex@0.19.1" in body and "mathlive@0.111.4" in body and "data-math" in body
    assert "ocr/" in t.get("/questions/").get_data(as_text=True)


def test_word_draft_shows_formulas_readably(app):
    from io import BytesIO
    from docx import Document
    from tests.test_submissions import add
    ids, eid = seed_subject(app), make_exam(app)
    t = new_client(app, "t1", "teacher")
    add(t, eid, ids, content=r"$\ce{H2SO4}$ ও $\frac{1}{2}mv^2$")
    doc = Document(BytesIO(t.get(f"/submissions/exam/{eid}/draft.docx").data))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "H₂SO₄ ও ½mv²" in text and "\\ce" not in text
