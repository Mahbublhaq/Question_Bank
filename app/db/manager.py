"""Manages the two independent databases (main + logs).

Rules:
- No cross-database foreign keys or transactions.
- Database is always chosen on the server by name ("main" / "logs"),
  never from client input.
- A failure in the logs database must never block the main application.
"""
import logging
import time
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import scoped_session, sessionmaker

log = logging.getLogger(__name__)

DB_CONFIG_KEYS = {"main": "MAIN_DATABASE_URL", "logs": "LOGS_DATABASE_URL"}


class DatabaseManager:
    def __init__(self):
        self.engines = {}
        self.sessions = {}
        self.storage_limit_mb = 1024

    def init_app(self, app):
        self.storage_limit_mb = app.config.get("DB_STORAGE_LIMIT_MB", 1024)
        for name, key in DB_CONFIG_KEYS.items():
            url = app.config.get(key)
            if not url:
                raise RuntimeError(f"{key} is not set. Copy .env.example to .env and fill it in.")
            self.engines[name] = self._make_engine(url)
            self.sessions[name] = scoped_session(
                sessionmaker(bind=self.engines[name], autoflush=False, expire_on_commit=False)
            )
        app.teardown_appcontext(self._remove_sessions)
        log.info("Database manager ready: %s", ", ".join(self.engines))

    @staticmethod
    def _make_engine(url):
        kwargs = {"pool_pre_ping": True}
        if url.startswith("postgresql"):
            # Neon free compute sleeps after idle; recycle + pre_ping reconnect safely.
            kwargs.update(
                pool_size=5,
                max_overflow=5,
                pool_recycle=300,
                connect_args={"connect_timeout": 15},
            )
        elif ":memory:" in url:
            from sqlalchemy.pool import StaticPool
            kwargs.update(poolclass=StaticPool, connect_args={"check_same_thread": False})
        return create_engine(url, **kwargs)

    def _remove_sessions(self, exc=None):
        for s in self.sessions.values():
            s.remove()

    def get_session(self, name):
        if name not in self.sessions:
            raise KeyError(f"Unknown database '{name}'")
        return self.sessions[name]

    @contextmanager
    def session_scope(self, name):
        """Transaction scope: commit on success, rollback on error."""
        session = self.get_session(name)
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise

    def health(self, name):
        """Real measurements only. Fields are None when not available."""
        result = {"name": name, "status": "down", "latency_ms": None,
                  "used_mb": None, "limit_mb": None, "error": None}
        try:
            engine = self.engines[name]
            start = time.perf_counter()
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
                result["latency_ms"] = round((time.perf_counter() - start) * 1000, 1)
                if engine.dialect.name == "postgresql":
                    size = conn.execute(text("SELECT pg_database_size(current_database())")).scalar()
                    result["used_mb"] = round(size / (1024 * 1024), 2)
                    result["limit_mb"] = self.storage_limit_mb
            result["status"] = "up"
        except Exception as exc:  # noqa: BLE001
            log.error("Health check failed for %s: %s", name, exc)
            result["error"] = exc.__class__.__name__
        return result

    def health_all(self):
        return {name: self.health(name) for name in self.engines}
