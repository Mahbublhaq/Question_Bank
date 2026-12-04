import logging
import os
from logging.handlers import RotatingFileHandler


def setup_logging(app):
    level = getattr(logging, str(app.config.get("LOG_LEVEL", "INFO")).upper(), logging.INFO)
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")

    root = logging.getLogger()
    root.setLevel(level)
    if any(getattr(h, "_qbank", False) for h in root.handlers):
        return  # already configured (avoids duplicate lines in tests/reload)

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    console._qbank = True
    root.addHandler(console)

    is_vercel = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))
    if not app.config.get("TESTING") and not is_vercel:
        os.makedirs("logs", exist_ok=True)
        file_handler = RotatingFileHandler(
            "logs/app.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"
        )
        file_handler.setFormatter(fmt)
        file_handler._qbank = True
        root.addHandler(file_handler)