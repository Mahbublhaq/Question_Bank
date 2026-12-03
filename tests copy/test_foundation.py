import pytest

from app.db import db_manager


def test_health_ok(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json["status"] == "ok"


def test_health_db_reports_both_databases(client):
    r = client.get("/health/db")
    assert r.status_code == 200
    assert set(r.json["databases"]) == {"main", "logs"}


def test_unknown_database_name_is_rejected(client):
    with pytest.raises(KeyError):
        db_manager.get_session("client_supplied_name")
