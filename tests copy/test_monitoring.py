import time

from sqlalchemy import select

from app.db import db_manager
from app.models import AuditLog, LoginHistory
from app.services import stats
from tests.conftest import login, make_user, new_client

H = {"X-CSRF-Token": "tok"}


def age_session(client, seconds):
    with client.session_transaction() as s:
        s["last_seen"] = time.time() - seconds


def audit_rows(app, action=None):
    with app.app_context():
        q = select(AuditLog)
        if action:
            q = q.where(AuditLog.action == action)
        return db_manager.get_session("logs").execute(q).scalars().all()


# ---------------------------------------------------------------- idle logout
def test_idle_too_long_logs_the_person_out(app):
    t = new_client(app, "t1", "teacher")
    assert t.get("/dashboard").status_code == 200
    age_session(t, app.config["IDLE_TIMEOUT_SECONDS"] + 5)
    r = t.get("/dashboard")
    assert r.status_code == 302 and "/auth/login" in r.location
    page = t.get("/auth/login").get_data(as_text=True)
    assert "নিজে নিজে logout" in page
    assert t.get("/dashboard").status_code == 302                       # really logged out


def test_activity_within_the_window_keeps_the_session(app):
    t = new_client(app, "t1", "teacher")
    for _ in range(3):
        age_session(t, app.config["IDLE_TIMEOUT_SECONDS"] - 10)          # almost idle, but not quite
        assert t.get("/dashboard").status_code == 200                    # each request renews the clock


def test_ping_renews_but_needs_login_and_csrf(app):
    t = new_client(app, "t1", "teacher")
    age_session(t, app.config["IDLE_TIMEOUT_SECONDS"] - 5)
    assert t.post("/auth/ping", headers=H).get_json()["ok"]
    with t.session_transaction() as s:
        assert time.time() - s["last_seen"] < 5
    assert t.post("/auth/ping").status_code == 400                       # no csrf token
    anon = app.test_client()
    r = anon.post("/auth/ping", headers=H)
    assert r.status_code == 401 and r.get_json()["login"] is True        # background request gets JSON, not a page


def test_background_polling_does_not_keep_a_session_alive(app):
    adm = new_client(app, "adm", "admin")
    age_session(adm, 30)
    adm.get("/admin/stats.json", headers={"X-Background": "1"})
    with adm.session_transaction() as s:
        assert time.time() - s["last_seen"] >= 29                        # untouched
    age_session(adm, app.config["IDLE_TIMEOUT_SECONDS"] + 5)
    assert adm.get("/admin/stats.json", headers={"X-Background": "1"}).status_code == 302


def test_timeout_can_be_switched_off(app):
    app.config["IDLE_TIMEOUT_SECONDS"] = 0
    t = new_client(app, "t1", "teacher")
    age_session(t, 100000)
    assert t.get("/dashboard").status_code == 200


def test_idle_logout_route_logs_out_and_is_audited(app):
    t = new_client(app, "t1", "teacher")
    t.get("/dashboard")
    r = t.get("/auth/idle-logout")
    assert r.status_code == 302 and t.get("/dashboard").status_code == 302
    assert any(a.action == "auth.idle_logout" for a in audit_rows(app))


def test_pages_carry_the_idle_settings(app):
    t = new_client(app, "t1", "teacher")
    body = t.get("/dashboard").get_data(as_text=True)
    assert f'data-idle="{app.config["IDLE_TIMEOUT_SECONDS"]}"' in body and "js/idle.js" in body and 'name="csrf-token"' in body
    assert 'data-idle="0"' in app.test_client().get("/auth/login").get_data(as_text=True)     # not on the login page


# ---------------------------------------------------------------- who is active
def test_active_users_are_counted_and_removed_on_logout(app):
    t1, t2 = new_client(app, "t1", "teacher"), new_client(app, "t2", "teacher")
    adm = new_client(app, "adm", "admin")
    t1.get("/dashboard"); t2.get("/questions/")
    data = adm.get("/admin/stats.json").get_json()
    names = {u["code"] for u in data["active_now"]}
    assert {"t1", "t2", "adm"} <= names and data["active_recent"] >= 3
    t2.post("/auth/logout", data={"_csrf": "tok"})
    names = {u["code"] for u in adm.get("/admin/stats.json").get_json()["active_now"]}
    assert "t2" not in names and "t1" in names


def test_idle_logout_removes_the_person_from_the_active_list(app):
    t = new_client(app, "t1", "teacher")
    adm = new_client(app, "adm", "admin")
    t.get("/dashboard")
    age_session(t, app.config["IDLE_TIMEOUT_SECONDS"] + 5)
    t.get("/dashboard")                                                  # server logs him out
    assert "t1" not in {u["code"] for u in adm.get("/admin/stats.json").get_json()["active_now"]}


# ---------------------------------------------------------------- live statistics
def test_stats_json_is_only_for_admins_and_has_real_sections(app):
    assert new_client(app, "t1", "teacher").get("/admin/stats.json").status_code == 403
    assert new_client(app, "op", "operator").get("/admin/stats.json").status_code == 403
    d = new_client(app, "adm", "admin").get("/admin/stats.json").get_json()
    assert {"server", "databases", "counts", "active_now", "active_recent", "week", "time"} <= set(d)
    assert [x["key"] for x in d["databases"]] == ["main", "logs"] and len(d["week"]) == 7
    assert d["server"]["available"] is True and 0 <= d["server"]["cpu"] <= 100 and 0 <= d["server"]["ram"] <= 100
    assert all(x["status"] == "up" for x in d["databases"])


def test_database_space_left_is_calculated_from_the_real_numbers(app, monkeypatch):
    fake = {"main": {"status": "up", "latency_ms": 12.0, "used_mb": 820.0, "limit_mb": 1000, "error": None},
            "logs": {"status": "up", "latency_ms": 9.0, "used_mb": 100.0, "limit_mb": 1000, "error": None}}
    monkeypatch.setattr(db_manager, "health_all", lambda: fake)
    main, logs = stats.database_stats()
    assert main["free_mb"] == 180.0 and main["percent"] == 82.0 and logs["free_mb"] == 900.0
    page = new_client(app, "adm", "admin").get("/dashboard").get_data(as_text=True)
    assert "বাকি ১৮০ MB" in page and 'class="bar warn"' in page and "৮২% ব্যবহৃত" in page


def test_unknown_numbers_are_shown_as_dashes_not_invented(app, monkeypatch):
    fake = {k: {"status": "up", "latency_ms": 5.0, "used_mb": None, "limit_mb": 1000, "error": None} for k in ("main", "logs")}
    monkeypatch.setattr(db_manager, "health_all", lambda: fake)
    assert all(d["free_mb"] is None and d["percent"] is None for d in stats.database_stats())
    monkeypatch.setattr(stats, "server_stats", lambda: {"available": False})
    page = new_client(app, "adm", "admin").get("/dashboard").get_data(as_text=True)
    assert "psutil ইনস্টল নেই" in page


def test_week_chart_counts_todays_activity(app):
    adm = new_client(app, "adm", "admin")                                # logging in wrote one login + one audit row
    week = adm.get("/admin/stats.json").get_json()["week"]
    assert week[-1]["actions"] >= 1 and week[-1]["logins"] >= 1 and max(w["a_pct"] for w in week) == 100
    assert sum(w["logins"] for w in week[:-1]) == 0


def test_dashboard_design_pieces(app):
    adm = new_client(app, "adm", "admin")
    body = adm.get("/dashboard").get_data(as_text=True)
    for piece in ("css/app.css", 'class="hero"', 'id="live"', "js/dash.js", 'class="bottomnav"', "এখন সক্রিয়", "সার্ভারের CPU", "মূল ডাটাবেস", "লগ ডাটাবেস"):
        assert piece in body, piece
    t = new_client(app, "t1", "teacher").get("/dashboard").get_data(as_text=True)
    assert 'id="live"' not in t and "js/dash.js" not in t and 'class="bottomnav"' in t and "প্রশ্নপত্র বানান" in t
    assert 'class="bottomnav"' not in app.test_client().get("/auth/login").get_data(as_text=True)


# ---------------------------------------------------------------- audit log
def test_admin_can_read_filter_and_page_the_audit_log_but_not_delete(app):
    adm = new_client(app, "adm", "admin")
    page = adm.get("/admin/audit").get_data(as_text=True)
    assert "Audit Log" in page and "auth.login" in page and "শুধু Super Admin" in page and 'name="ids"' not in page
    assert "auth.login" in adm.get("/admin/audit?q=login").get_data(as_text=True)
    assert "auth.login" not in adm.get("/admin/audit?q=zzzz-none").get_data(as_text=True)
    assert "লগইন ইতিহাস" in adm.get("/admin/audit?kind=logins").get_data(as_text=True)
    assert adm.post("/admin/audit/clear", data={"_csrf": "tok", "kind": "audit", "mode": "all", "confirm": "DELETE"}).status_code == 403
    assert len(audit_rows(app)) >= 1


def test_super_admin_deletes_old_selected_and_all_logs_and_it_is_recorded(app):
    root = new_client(app, "root", "super_admin")
    with app.app_context():                                              # make some old rows
        from datetime import datetime, timedelta, timezone
        with db_manager.session_scope("logs") as s:
            for i in range(5):
                s.add(AuditLog(action="old.event", actor_code="x", created_at=datetime.now(timezone.utc) - timedelta(days=100 + i)))
            s.add(AuditLog(action="new.event", actor_code="x"))
    assert "old.event" in root.get("/admin/audit").get_data(as_text=True)
    root.post("/admin/audit/clear", data={"_csrf": "tok", "kind": "audit", "mode": "older", "days": "30"})
    assert len(audit_rows(app, "old.event")) == 0 and len(audit_rows(app, "new.event")) == 1
    cleared = audit_rows(app, "audit.cleared")
    assert len(cleared) == 1 and '"deleted": 5' in cleared[0].details and cleared[0].actor_code == "root"
    bad = root.post("/admin/audit/clear", data={"_csrf": "tok", "kind": "audit", "mode": "older", "days": "0"})
    assert "৩৬৫০" in root.get(bad.location).get_data(as_text=True)
    victim = audit_rows(app, "new.event")[0].id
    root.post("/admin/audit/clear", data={"_csrf": "tok", "kind": "audit", "mode": "selected", "ids": [str(victim)]})
    assert len(audit_rows(app, "new.event")) == 0
    root.post("/admin/audit/clear", data={"_csrf": "tok", "kind": "audit", "mode": "selected"})              # nothing picked
    root.post("/admin/audit/clear", data={"_csrf": "tok", "kind": "audit", "mode": "all", "confirm": "delete"})  # wrong word
    assert len(audit_rows(app)) >= 3
    root.post("/admin/audit/clear", data={"_csrf": "tok", "kind": "audit", "mode": "all", "confirm": "DELETE"})
    left = [a.action for a in audit_rows(app)]
    assert left == ["audit.cleared"]                                     # only the record of the deletion itself remains


def test_login_history_can_be_cleared_separately(app):
    root = new_client(app, "root", "super_admin")
    with app.app_context():
        assert db_manager.get_session("logs").execute(select(LoginHistory)).scalars().first() is not None
    root.post("/admin/audit/clear", data={"_csrf": "tok", "kind": "logins", "mode": "all", "confirm": "DELETE"})
    with app.app_context():
        assert db_manager.get_session("logs").execute(select(LoginHistory)).scalars().first() is None
    assert any(a.action == "audit.cleared" and '"kind": "logins"' in a.details for a in audit_rows(app))
    assert len(audit_rows(app, "auth.login")) >= 1                       # the other log is untouched


def test_teachers_cannot_open_the_audit_page(app):
    t = new_client(app, "t1", "teacher")
    assert t.get("/admin/audit").status_code == 403
    assert t.post("/admin/audit/clear", data={"_csrf": "tok", "mode": "all", "confirm": "DELETE"}).status_code == 403
