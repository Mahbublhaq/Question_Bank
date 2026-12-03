from flask import Blueprint

bp = Blueprint("curriculum", __name__, url_prefix="/curriculum")

from . import routes  # noqa: E402,F401
