from flask import Blueprint

bp = Blueprint("admin", __name__, url_prefix="/admin")

from . import routes       # noqa: E402,F401
from . import assignments  # noqa: E402,F401
from . import monitoring   # noqa: E402,F401
