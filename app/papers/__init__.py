from flask import Blueprint

from app.services.paper_service import bn

bp = Blueprint("papers", __name__, url_prefix="/paper")


@bp.app_template_filter("bn")
def bn_filter(value):
    return bn(value)


from . import routes  # noqa: E402,F401
