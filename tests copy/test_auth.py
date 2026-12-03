from sqlalchemy import select

from app.db import db_manager
from app.models import LoginHistory, User
from tests.conftest import login, make_user, new_client


def test_home_redirects_to_login(client):
    r = client.get("/")
    assert r.status_code == 302 and "/auth/login" in r.location


def test_login_success_and_wrong_password(app, client):
    make_user(app, "t1", "teacher")
    assert login(client, "t1", "wrong").status_code == 401
    assert login(client, "t1").status_code == 302
    assert client.get("/dashboard").status_code == 200
    with app.app_context():
        rows = db_manager.get_session("logs").execute(select(LoginHistory)).scalars().all()
        assert [r.success for r in rows] == [False, True]


def test_lockout_after_five_failures(app, client):
    make_user(app, "t1", "teacher")
    for _ in range(5):
        login(client, "t1", "bad")
    assert login(client, "t1").status_code == 429


def test_login_without_csrf_is_rejected(app, client):
    make_user(app, "t1", "teacher")
    assert client.post("/auth/login", data={"user_code": "t1", "password": "Passw0rd!"}).status_code == 400


def test_teacher_cannot_open_admin_pages(app):
    c = new_client(app, "t1", "teacher")
    for path in ("/admin/users", "/admin/audit", "/admin/system"):
        assert c.get(path).status_code == 403


def test_admin_creates_teacher(app):
    c = new_client(app, "adm", "admin")
    r = c.post("/admin/users/new", data={"user_code": "teacher01", "full_name": "Rahim",
                                         "role": "teacher", "_csrf": "tok"})
    assert r.status_code == 200
    with app.app_context():
        u = db_manager.get_session("main").execute(select(User).where(User.user_code == "teacher01")).scalar_one()
        assert u.must_change_password


def test_admin_cannot_create_super_admin(app):
    c = new_client(app, "adm", "admin")
    c.post("/admin/users/new", data={"user_code": "sa2", "full_name": "X", "role": "super_admin", "_csrf": "tok"})
    with app.app_context():
        assert db_manager.get_session("main").execute(select(User).where(User.user_code == "sa2")).scalar_one_or_none() is None
