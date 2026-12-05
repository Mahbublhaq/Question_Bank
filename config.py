import os
from dotenv import load_dotenv

load_dotenv()


def _normalize_url(url):
    """Make any pasted Neon/Vercel database URL work with the installed psycopg2 driver."""
    if not url:
        return url
    url = url.strip().strip('"').strip("'").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql+psycopg://"):          # psycopg 3 name; this project uses psycopg2
        url = "postgresql://" + url[len("postgresql+psycopg://"):]
    return url


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "")
    MAIN_DATABASE_URL = _normalize_url(os.getenv("MAIN_DATABASE_URL"))
    LOGS_DATABASE_URL = _normalize_url(os.getenv("LOGS_DATABASE_URL"))
    DB_STORAGE_LIMIT_MB = int(os.getenv("DB_STORAGE_LIMIT_MB", "1024"))
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
    SCHOOL_NAME = os.getenv("SCHOOL_NAME", "এডুকেয়ার আইডিয়াল স্কুল অ্যান্ড কলেজ")

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 8  # 8 hours
    # log out automatically after this many seconds without any activity (0 = never)
    IDLE_TIMEOUT_SECONDS = int(os.getenv("IDLE_TIMEOUT_SECONDS", "60"))
    MAX_CONTENT_LENGTH = 30 * 1024 * 1024  # 30 MB request cap

    # --- OCR (image -> questions) through the Gemini API ---
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
    # comma separated; the next model is tried if one is rate limited or unavailable
    GEMINI_MODELS = [m.strip() for m in os.getenv("GEMINI_MODEL", "gemini-3.5-flash,gemini-3.5-flash-lite").split(",") if m.strip()]
    OCR_MAX_FILES = 5
    OCR_MAX_FILE_MB = 8
    OCR_TOTAL_MB = 14
    OCR_USER_DAILY_LIMIT = int(os.getenv("OCR_USER_DAILY_LIMIT", "10"))
    OCR_GLOBAL_DAILY_LIMIT = int(os.getenv("OCR_GLOBAL_DAILY_LIMIT", "200"))
    # --- "Educare AI Assistant" (Gemini behind the scenes) ---
    AI_USER_DAILY_LIMIT = int(os.getenv("AI_USER_DAILY_LIMIT", "30"))
    AI_GLOBAL_DAILY_LIMIT = int(os.getenv("AI_GLOBAL_DAILY_LIMIT", "300"))


class DevelopmentConfig(Config):
    DEBUG = True
    AUTO_CREATE_TABLES = True   # creates missing tables at startup (never changes existing ones)


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = True


class TestingConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret-key"
    MAIN_DATABASE_URL = "sqlite:///:memory:"
    LOGS_DATABASE_URL = "sqlite:///:memory:"
    GEMINI_API_KEY = "test-key"


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}


def get_config(name=None):
    name = name or os.getenv("FLASK_ENV", "development")
    return CONFIG_MAP.get(name, DevelopmentConfig)
