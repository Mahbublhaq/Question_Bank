from flask import Blueprint, jsonify

from app.db import db_manager

bp = Blueprint("health", __name__)


@bp.get("/health")
def health():
    return jsonify(status="ok")


@bp.get("/health/db")
def health_db():
    report = db_manager.health_all()
    ok = all(item["status"] == "up" for item in report.values())
    return jsonify(status="ok" if ok else "degraded", databases=report), (200 if ok else 503)
