import pytest

from app import create_app
from app.cli import create_all_tables
from app.db import db_manager
from app.models import User
from app.services.security import hash_password, login_throttle


@pytest.fixture()
def app():
    app = create_app("testing")
    with app.app_context():
        create_all_tables()
    login_throttle._fails.clear()
    return app


@pytest.fixture()
def client(app):
    return app.test_client()


def make_user(app, code, role, password="Passw0rd!", must_change=False, active=True):
    with app.app_context():
        with db_manager.session_scope("main") as s:
            s.add(User(user_code=code, full_name=f"Name {code}", role=role,
                       password_hash=hash_password(password),
                       must_change_password=must_change, is_active=active))


def login(client, code, password="Passw0rd!"):
    with client.session_transaction() as sess:
        sess["_csrf"] = "tok"
    return client.post("/auth/login", data={"user_code": code, "password": password, "_csrf": "tok"})


def new_client(app, code, role):
    """A separate logged-in browser for a freshly created user."""
    make_user(app, code, role)
    if role == "teacher":
        assign_all_subjects(app)
    if role == "operator":
        assign_all_classes(app, code)
    c = app.test_client()
    assert login(c, code).status_code == 302
    with c.session_transaction() as sess:   # login clears the session, so set the token again
        sess["_csrf"] = "tok"
    return c


def assign_all_subjects(app):
    """Give every teacher every existing subject (tests that are not about assignments)."""
    from sqlalchemy import select
    from app.models import Subject, TeacherSubject
    from app.services.assignments import set_teacher_subjects
    with app.app_context():
        with db_manager.session_scope("main") as s:
            sids = set(s.execute(select(Subject.id)).scalars())
            for t in s.execute(select(User).where(User.role == "teacher")).scalars():
                set_teacher_subjects(s, t.id, sids)


def assign_all_classes(app, code):
    from sqlalchemy import select
    from app.models import CLASS_ORDER
    from app.services.assignments import set_operator_classes
    with app.app_context():
        with db_manager.session_scope("main") as s:
            uid = s.execute(select(User.id).where(User.user_code == code)).scalar_one()
            set_operator_classes(s, uid, CLASS_ORDER)


def mock_gemini(monkeypatch, text="উত্তর"):
    """Replace the network call to Google with a canned answer. Returns the list of calls."""
    import json
    from app.services import ocr_service
    calls = []

    def fake(url, headers, body, timeout=90):
        calls.append((url, headers, body))
        return 200, json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]}).encode()
    monkeypatch.setattr(ocr_service, "default_transport", fake)
    return calls
