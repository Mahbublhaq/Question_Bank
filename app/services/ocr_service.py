"""Image/PDF -> list of questions, using the Gemini API.

Nothing here saves to the database: the caller shows the result to the teacher,
who must review and confirm. The provider is isolated so it can be replaced."""
import base64
import json
import logging
import re
import urllib.error
import urllib.request

from app.models import QTYPES

log = logging.getLogger(__name__)

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_QUESTIONS = 100
LABELS = ["A", "B", "C", "D"]
PREFIX = re.compile(r"^\s*(?:\(?[A-Da-dক-ঘ]\)|[A-Da-dক-ঘ][.):।]|\([১২৩৪1-4]\))\s*")

PROMPT = """You read photos or scans of school exam questions (Bangladesh, Bengali and/or English).
Extract EVERY question you can see, in reading order, and return ONLY JSON of this shape:
{"questions":[{"content":"...","type":"mcq|short|broad|creative|true_false|fill_blank|matching|descriptive",
"marks":number or null,"options":["...","..."],"correct":"A|B|C|D or null","answer":"..."}]}
Rules:
- Keep the original language. Do NOT translate and do NOT fix the teacher's wording.
- Remove the question number from "content". Remove labels like A. / ক) from options.
- Multiple choice: put the choices in "options" (in order) and use type "mcq".
- Creative (সৃজনশীল) questions: one item containing the whole stem and its parts (ক, খ, গ, ঘ) in "content".
- Write mathematical expressions in LaTeX between single dollar signs, e.g. $\\frac{a}{b}$, $x^2$.
- Write chemical formulas and reactions with \\ce{} between dollar signs, e.g. $\\ce{H2SO4}$, $\\ce{2H2 + O2 -> 2H2O}$.
- Use "marks" only if a mark is printed next to the question, otherwise null.
- Use "correct" and "answer" only if the page clearly shows an answer; otherwise null and "". Never invent answers.
- If a word is unreadable write [?] instead of guessing.
- If you find no questions, return {"questions":[]}."""


class OcrError(Exception):
    """Message is safe to show to the teacher (Bengali)."""


def sniff_mime(data):
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:5] == b"%PDF-":
        return "application/pdf"
    return None


def validate_files(files, max_files, max_file_mb, total_mb):
    """files: list of (filename, bytes). Returns list of (mime, bytes)."""
    files = [f for f in files if f[1]]
    if not files:
        raise OcrError("কোনো ফাইল নির্বাচন করা হয়নি।")
    if len(files) > max_files:
        raise OcrError(f"একবারে সর্বোচ্চ {max_files}টি ফাইল দেওয়া যায়।")
    total, out = 0, []
    for name, data in files:
        mime = sniff_mime(data)          # judge by content, not by file name
        if not mime:
            raise OcrError(f"'{name}' সমর্থিত নয়। শুধু JPG, PNG, WEBP ছবি বা PDF দিন।")
        if len(data) > max_file_mb * 1024 * 1024:
            raise OcrError(f"'{name}' {max_file_mb} MB-এর বেশি বড়।")
        total += len(data)
        out.append((mime, data))
    if total > total_mb * 1024 * 1024:
        raise OcrError(f"সব ফাইল মিলিয়ে {total_mb} MB-এর বেশি হতে পারবে না।")
    return out


def default_transport(url, headers, body, timeout=90):
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except (urllib.error.URLError, TimeoutError, OSError):
        raise OcrError("Google-এর সার্ভারের সঙ্গে সংযোগ হয়নি। ইন্টারনেট দেখে আবার চেষ্টা করুন।")


def _call_gemini(api_key, models, parts, transport):
    body = json.dumps({"contents": [{"parts": parts}],
                       "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}}).encode()
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
    last = "Google-এর সেবা এখন সাড়া দিচ্ছে না।"
    for model in models:
        status, raw = transport(API_URL.format(model=model), headers, body)
        if status == 200:
            return raw
        log.warning("Gemini %s returned HTTP %s", model, status)       # never log the key
        if status in (400, 401, 403):
            msg = raw.decode("utf-8", "ignore").lower()
            if "api key" in msg or status in (401, 403):
                raise OcrError("API key ঠিক নেই বা এই key-র অনুমতি নেই। Admin-কে জানান।")
            raise OcrError("Google ফাইলটি গ্রহণ করেনি। ছোট বা পরিষ্কার ছবি দিয়ে চেষ্টা করুন।")
        if status == 429:
            last = "আজকের বা এই মুহূর্তের বিনামূল্যের সীমা শেষ। কিছুক্ষণ পরে আবার চেষ্টা করুন।"
        elif status == 404:
            last = "AI model পাওয়া যায়নি। Admin-কে .env-এর GEMINI_MODEL ঠিক করতে বলুন।"
        # 429 / 404 / 5xx: try the next model
    raise OcrError(last)


def _extract_text(raw):
    try:
        data = json.loads(raw)
    except ValueError:
        raise OcrError("Google-এর উত্তর বোঝা যায়নি। আবার চেষ্টা করুন।")
    if data.get("promptFeedback", {}).get("blockReason"):
        raise OcrError("ছবিটি প্রক্রিয়া করা যায়নি। অন্য ছবি দিয়ে চেষ্টা করুন।")
    cands = data.get("candidates") or []
    if not cands:
        raise OcrError("ছবি থেকে কোনো উত্তর পাওয়া যায়নি। আবার চেষ্টা করুন।")
    parts = (cands[0].get("content") or {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts)


def parse_questions(text):
    """Turn the model's JSON text into clean question dicts."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    try:
        data = json.loads(text)
    except ValueError:
        i, j = text.find("{"), text.rfind("}")
        try:
            data = json.loads(text[i:j + 1])
        except ValueError:
            raise OcrError("প্রশ্নগুলো পড়া যায়নি। আরও পরিষ্কার ছবি দিয়ে আবার চেষ্টা করুন।")
    items = data.get("questions", []) if isinstance(data, dict) else data
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        content = str(it.get("content") or "").strip()[:10000]
        if not content:
            continue
        opts = [PREFIX.sub("", str(o)).strip() for o in (it.get("options") or []) if str(o).strip()]
        options = dict(zip(LABELS, opts[:4]))
        qtype = it.get("type") if it.get("type") in QTYPES else ("mcq" if len(options) >= 2 else "short")
        if qtype == "mcq" and len(options) < 2:
            qtype = "short"
        correct = str(it.get("correct") or "").strip().upper()
        correct = {"ক": "A", "খ": "B", "গ": "C", "ঘ": "D"}.get(correct, correct)
        try:
            marks = float(it.get("marks"))
            marks = marks if 0 < marks <= 1000 else None
        except (TypeError, ValueError):
            marks = None
        out.append({"content": content, "qtype": qtype, "marks": marks, "options": options,
                    "correct": correct if correct in options else "",
                    "answer": str(it.get("answer") or "").strip()[:10000]})
        if len(out) >= MAX_QUESTIONS:
            break
    return out


def extract_questions(files, api_key, models, transport=None):
    """files: list of (mime, bytes) already validated. Returns list of question dicts."""
    if not api_key:
        raise OcrError("OCR চালু করা নেই (GEMINI_API_KEY নেই)।")
    parts = [{"text": PROMPT}]
    for mime, data in files:
        parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode()}})
    raw = _call_gemini(api_key, models, parts, transport or default_transport)
    return parse_questions(_extract_text(raw))
