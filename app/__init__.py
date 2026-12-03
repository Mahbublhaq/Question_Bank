import logging

from flask import Flask, render_template

from config import get_config
from app.db import db_manager
from app.logging_config import setup_logging


def create_app(config_name=None):
    app = Flask(__name__)
    app.config.from_object(get_config(config_name))

    setup_logging(app)

    if not app.config["SECRET_KEY"]:
        raise RuntimeError("SECRET_KEY is not set. Fill it in your .env file.")

    db_manager.init_app(app)

    if app.config.get("AUTO_CREATE_TABLES"):
        try:
            from app.cli import create_all_tables
            create_all_tables()
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).warning("Could not create tables at startup: %s", exc.__class__.__name__)

    import importlib
    from app.auth import load_current_user
    from app.services.security import check_csrf, csrf_token
    from app.models import ROLE_LABELS

    # every module listed here exposes a blueprint called `bp`
    for name in ("health", "main", "auth", "admin", "curriculum", "questions", "exams", "submissions",
                 "ocr", "review", "papers", "ai"):
        app.register_blueprint(importlib.import_module(f"app.{name}").bp)

    app.before_request(load_current_user)
    app.before_request(check_csrf)
    app.jinja_env.globals["csrf_token"] = csrf_token

    from app.services.permissions import has_permission
    app.jinja_env.globals["can"] = has_permission
    app.jinja_env.globals["ROLE_LABELS"] = ROLE_LABELS

    from app.services.timeutil import fmt_dhaka
    app.jinja_env.filters["dhaka"] = fmt_dhaka

    from app.cli import register_cli
    register_cli(app)

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        return resp

    def _error_page(code, msg):
        return render_template("error.html", code=code, msg=msg), code

    @app.errorhandler(400)
    def bad_request(_):
        return _error_page(400, "অনুরোধটি সঠিক নয় (নিরাপত্তা যাচাই ব্যর্থ)।")

    @app.errorhandler(403)
    def forbidden(_):
        return _error_page(403, "এই পাতা দেখার অনুমতি আপনার নেই।")

    @app.errorhandler(404)
    def not_found(_):
        return _error_page(404, "পাতাটি পাওয়া যায়নি।")

    @app.errorhandler(413)
    def too_large(_):
        return _error_page(413, "ফাইল বেশি বড়। কম ফাইল বা ছোট ছবি দিন।")

    from sqlalchemy.exc import SQLAlchemyError

    @app.errorhandler(SQLAlchemyError)
    def database_error(exc):
        logging.getLogger(__name__).exception("Database error: %s", exc)
        return _error_page(500, "ডাটাবেসে সমস্যা হয়েছে। সার্ভার চালু থাকা Terminal-এর লেখা দেখুন। "
                                "Table না থাকলে `flask --app run.py init-db` চালান।")

    @app.errorhandler(500)
    def server_error(exc):
        logging.getLogger(__name__).exception("Unhandled error: %s", exc)
        return _error_page(500, "সার্ভারে সমস্যা হয়েছে। Terminal-এর লেখা দেখুন।")

    return app
