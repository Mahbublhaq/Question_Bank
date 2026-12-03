from flask import Blueprint

bp = Blueprint("exams", __name__, url_prefix="/exams")

from . import routes  # noqa: E402,F401
