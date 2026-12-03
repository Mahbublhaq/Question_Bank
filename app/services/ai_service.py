"""'Educare AI Assistant': helps with question wording, spelling and ideas. The model runs on
Gemini behind the scenes. It only returns text; nothing is ever saved or changed by it."""
import json

from app.services import ocr_service
from app.services.ocr_service import OcrError

ASSISTANT_RULES = """তুমি "এডুকেয়ার AI Assistant", বাংলাদেশের একটি স্কুলের শিক্ষকদের প্রশ্নপত্র তৈরিতে সাহায্য করো।
- শিক্ষক যে ভাষায় লিখেছেন (বাংলা বা English) সেই ভাষাতেই উত্তর দাও।
- শুধু যা চাওয়া হয়েছে তাই করো: বানান ঠিক করা, ভাষা সুন্দর করা, প্রশ্ন সহজ বা কঠিন করা, নতুন প্রশ্ন বানানো, উত্তর বা ব্যাখ্যা লেখা।
- প্রশ্ন বানালে সরাসরি প্রশ্নটাই দাও, লম্বা ভূমিকা লিখো না। MCQ হলে অপশন ক) খ) গ) ঘ) দাও এবং শেষে সঠিক উত্তর লিখো।
- গণিত ও বিজ্ঞানের সূত্র দুটি ডলার চিহ্নের মাঝে LaTeX-এ লেখো, যেমন $x^2$। রাসায়নিক সূত্র লেখো $\\ce{H2SO4}$ আকারে।
- NCTB-র অফিসিয়াল অধ্যায়ের নাম বা সিলেবাস বানিয়ে বলবে না। নিশ্চিত না হলে বলো যে নিশ্চিত নও।
- শিক্ষার্থীর ব্যক্তিগত তথ্য চাইবে না।"""


def ask(api_key, models, prompt, transport=None):
    """Returns the assistant's text. Raises OcrError (message safe to show) on failure."""
    if not api_key:
        raise OcrError("AI সহকারী চালু করা নেই (GEMINI_API_KEY নেই)।")
    body = json.dumps({"contents": [{"parts": [{"text": ASSISTANT_RULES + "\n\nশিক্ষকের অনুরোধ:\n" + prompt}]}],
                       "generationConfig": {"temperature": 0.4}}).encode()
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
    transport = transport or ocr_service.default_transport          # looked up now so tests can replace it
    last = "AI সহকারী এখন সাড়া দিচ্ছে না। একটু পরে আবার চেষ্টা করুন।"
    for model in models:
        status, raw = transport(ocr_service.API_URL.format(model=model), headers, body)
        if status == 200:
            text = ocr_service._extract_text(raw).strip()
            if not text:
                raise OcrError("AI কোনো উত্তর দেয়নি। অনুরোধটি অন্যভাবে লিখে দেখুন।")
            return text
        if status in (400, 401, 403):
            raise OcrError("AI সহকারীর API key ঠিক নেই বা অনুমতি নেই। Admin-কে জানান।")
        if status == 429:
            last = "AI-এর বিনামূল্যের সীমা এই মুহূর্তে শেষ। কিছুক্ষণ পরে আবার চেষ্টা করুন।"
    raise OcrError(last)
