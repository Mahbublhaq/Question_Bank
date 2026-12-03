from flask import abort, current_app, g, jsonify, request

from app.auth import permission_required
from app.ai import bp
from app.services import ai_service, ocr_usage
from app.services.audit import audit
from app.services.ocr_service import OcrError


@bp.post("/ask")
@permission_required("ai.use")
def ask():
    data = request.get_json(silent=True) or {}
    prompt = str(data.get("prompt") or "").strip()
    if not prompt:
        return jsonify(ok=False, error="কী জানতে চান লিখুন।"), 400
    if len(prompt) > 4000:
        return jsonify(ok=False, error="লেখা বেশি বড়। ৪০০০ অক্ষরের মধ্যে লিখুন।"), 400
    cfg = current_app.config
    err = ocr_usage.check_limits(g.user.id, cfg["AI_USER_DAILY_LIMIT"], cfg["AI_GLOBAL_DAILY_LIMIT"], kind="ai")
    if err:
        return jsonify(ok=False, error=err), 429
    try:
        text = ai_service.ask(cfg["GEMINI_API_KEY"], cfg["GEMINI_MODELS"], prompt)
    except OcrError as exc:
        ocr_usage.record(g.user.id, 0, 0, False, str(exc), kind="ai")
        return jsonify(ok=False, error=str(exc)), 502
    ocr_usage.record(g.user.id, 0, 0, True, kind="ai")
    audit("ai.asked", actor=g.user, details={"chars": len(prompt)})      # the text itself is not stored
    return jsonify(ok=True, text=text)
